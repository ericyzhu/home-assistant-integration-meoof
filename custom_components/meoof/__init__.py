from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.components.frontend import add_extra_js_url
from aiohttp import web
import asyncio
import pathlib
import shutil
import base64
import io
from PIL import Image

from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, PLATFORMS
from .coordinator import MeoofCoordinator
from .runtime_client import MeoofRuntimeClient


FRONTEND_URL = "/meoof_static/meoof-card.js?v=1.0.1"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Register bundled Lovelace cards before config entries start refreshing."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("frontend_registered"):
        return

    frontend_path = pathlib.Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths([
        StaticPathConfig("/meoof_static", str(frontend_path), False)
    ])
    add_extra_js_url(hass, FRONTEND_URL)
    domain_data["frontend_registered"] = True


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up integration-level resources before config entry setup can block."""
    await _async_register_frontend(hass)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


class MeoofPlaybackView(HomeAssistantView):
    """Serve downloaded playback MP4s via signed, non-public URLs."""

    url = "/api/meoof/playback/{filename}"
    name = "api:meoof:playback"
    requires_auth = False

    async def get(self, request, filename):
        if pathlib.Path(filename).name != filename or not filename.lower().endswith(".mp4"):
            raise web.HTTPNotFound()
        hass = request.app["hass"]
        for coordinator in hass.data.get(DOMAIN, {}).values():
            profiles = getattr(getattr(coordinator, "client", None), "pet_profiles", None)
            if profiles is None:
                continue
            if not profiles.valid_playback_token(filename, request.query.get("token")):
                continue
            path = profiles.root / "playback" / filename
            if not path.is_file():
                raise web.HTTPNotFound()
            return await self._serve(request, path)
        raise web.HTTPNotFound()

    async def _serve(self, request, path):
        size = path.stat().st_size
        start, end, status = 0, max(0, size - 1), 200
        range_header = request.headers.get("Range", "")
        if range_header.startswith("bytes="):
            spec = range_header[6:].split(",", 1)[0].strip()
            try:
                if spec.startswith("-"):
                    start = max(0, size - int(spec[1:]))
                else:
                    first, _, last = spec.partition("-")
                    start = int(first) if first else 0
                    end = int(last) if last else size - 1
                if start < 0 or start >= size or end < start:
                    raise ValueError
                end = min(end, size - 1)
                status = 206
            except (ValueError, TypeError):
                raise web.HTTPRequestRangeNotSatisfiable(
                    headers={"Content-Range": f"bytes */{size}"}) from None
        length = max(0, end - start + 1)
        response = web.StreamResponse(status=status, headers={
            "Content-Type": "video/mp4",
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "Cache-Control": "private, max-age=3600",
        })
        if status == 206:
            response.headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        await response.prepare(request)
        if length:
            with path.open("rb") as file:
                file.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = await asyncio.to_thread(file.read, min(65536, remaining))
                    if not chunk:
                        break
                    await response.write(chunk)
                    remaining -= len(chunk)
        await response.write_eof()
        return response


class MeoofEatingSnapshotView(HomeAssistantView):
    """Serve archived eating snapshots to authenticated HA users."""

    url = "/api/meoof/eating_snapshot/{filename}"
    name = "api:meoof:eating_snapshot"
    requires_auth = False

    async def get(self, request, filename):
        if pathlib.Path(filename).name != filename or not filename.lower().endswith(".jpg"):
            raise web.HTTPNotFound()
        hass = request.app["hass"]
        for coordinator in hass.data.get(DOMAIN, {}).values():
            client = getattr(coordinator, "client", None)
            profiles = getattr(client, "pet_profiles", None)
            if profiles is None:
                continue
            if not profiles.valid_snapshot_token(filename, request.query.get("token")):
                continue
            if not any(event.get("snapshot") == filename
                       for event in profiles.data.get("events", [])):
                continue
            path = profiles.root / "snapshots" / filename
            try:
                image = await asyncio.to_thread(path.read_bytes)
            except OSError:
                raise web.HTTPNotFound() from None
            return web.Response(body=image, content_type="image/jpeg",
                                headers={"Cache-Control": "private, max-age=3600"})
        raise web.HTTPNotFound()


def _coordinator(hass):
    return next((value for value in hass.data.get(DOMAIN, {}).values()
                 if getattr(value, "client", None)), None)


class MeoofProfileImageView(HomeAssistantView):
    url = "/api/meoof/profile_image/{name}/{filename}"
    name = "api:meoof:profile_image"
    requires_auth = False

    async def get(self, request, name, filename):
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPNotFound()
        if not coordinator.client.pet_profiles.valid_profile_token(
                name, filename, request.query.get("token")):
            raise web.HTTPNotFound()
        image = await asyncio.to_thread(
            coordinator.client.pet_profiles.profile_image, name, filename)
        if image is None:
            raise web.HTTPNotFound()
        return web.Response(body=image, content_type="image/jpeg",
                            headers={"Cache-Control": "private, max-age=300"})


class MeoofSmartFeedSnapshotView(HomeAssistantView):
    """Serve signed smart-feed snapshots without exposing /config/www."""

    url = "/api/meoof/smart_feed_snapshot/{filename}"
    name = "api:meoof:smart_feed_snapshot"
    requires_auth = False

    async def get(self, request, filename):
        if pathlib.Path(filename).name != filename or not filename.lower().endswith(".jpg"):
            raise web.HTTPNotFound()
        hass = request.app["hass"]
        for coordinator in hass.data.get(DOMAIN, {}).values():
            client = getattr(coordinator, "client", None)
            if client is None or not client.pet_profiles.valid_smart_feed_snapshot_token(
                    filename, request.query.get("token")):
                continue
            if not any(record.get("snapshot_file") == filename
                       for record in client._smart_feed_state.get("records", [])):
                continue
            try:
                image = await asyncio.to_thread(
                    (client._smart_feed_snapshot_dir / filename).read_bytes)
            except OSError:
                raise web.HTTPNotFound() from None
            return web.Response(body=image, content_type="image/jpeg",
                                headers={"Cache-Control": "private, max-age=300"})
        raise web.HTTPNotFound()


class MeoofManageView(HomeAssistantView):
    url = "/api/meoof/manage"
    name = "api:meoof:manage"
    requires_auth = True

    async def get(self, request):
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPServiceUnavailable()
        data = await asyncio.to_thread(coordinator.client.pet_profiles.manage_data)
        return self.json(data)

    async def post(self, request):
        coordinator = _coordinator(request.app["hass"])
        if coordinator is None:
            raise web.HTTPServiceUnavailable()
        body = await request.json()
        action = body.get("action")
        profiles = coordinator.client.pet_profiles
        try:
            if action == "reclassify":
                await asyncio.to_thread(profiles.reclassify_event,
                                        body["snapshot"], body["pet"],
                                        bool(body.get("learn")))
            elif action == "delete_event":
                await asyncio.to_thread(profiles.delete_event, body["snapshot"])
            elif action == "delete_sample":
                await asyncio.to_thread(profiles.delete_profile_sample,
                                        body["pet"], body["filename"])
            elif action == "upload_sample":
                raw = body["image"].split(",", 1)[-1]
                image_bytes = base64.b64decode(raw, validate=True)
                with Image.open(io.BytesIO(image_bytes)) as image:
                    image.thumbnail((1600, 1600))
                    image = image.convert("RGB")
                    output = io.BytesIO()
                    image.save(output, "JPEG", quality=90)
                await asyncio.to_thread(profiles.add_profile_sample,
                                        body["pet"], output.getvalue())
            else:
                raise ValueError("unknown action")
        except (KeyError, ValueError, OSError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        await coordinator.async_request_refresh()
        return self.json({"ok": True})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    domain_data = hass.data.setdefault(DOMAIN, {})
    # Keep this idempotent fallback for config-entry reloads and test harnesses
    # that call async_setup_entry directly without running async_setup first.
    await _async_register_frontend(hass)
    if not domain_data.get("snapshot_view_registered"):
        hass.http.register_view(MeoofPlaybackView)
        hass.http.register_view(MeoofEatingSnapshotView)
        hass.http.register_view(MeoofProfileImageView)
        hass.http.register_view(MeoofSmartFeedSnapshotView)
        hass.http.register_view(MeoofManageView)
        domain_data["snapshot_view_registered"] = True
    client = MeoofRuntimeClient(hass, entry)
    await client.async_load_unit_type()
    coordinator = MeoofCoordinator(hass, client)
    await asyncio.to_thread(coordinator.client.pet_profiles.load)
    await coordinator.async_config_entry_first_refresh()
    domain_data[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.client.start_event_monitor(coordinator.async_request_refresh)
    await coordinator.client.start_smart_feed_monitor()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await hass.data[DOMAIN][entry.entry_id].client.stop_camera()
        await hass.data[DOMAIN][entry.entry_id].client.stop_event_monitor()
        await hass.data[DOMAIN][entry.entry_id].client.stop_smart_feed_monitor()
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove private integration data when the last config entry is deleted."""
    if any(item.entry_id != entry.entry_id
           for item in hass.config_entries.async_entries(DOMAIN)):
        return
    await hass.async_add_executor_job(
        shutil.rmtree, hass.config.path(".meoof"), True)

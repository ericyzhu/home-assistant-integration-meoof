import asyncio

from homeassistant.components.camera import Camera
from aiohttp import web

from .const import DOMAIN
from .entity import MeoofEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MeoofCamera(coordinator, entry)])


class MeoofCamera(MeoofEntity, Camera):
    _attr_name = "实时监控"
    _attr_icon = "mdi:cctv"
    _attr_content_type = "image/jpeg"

    def __init__(self, coordinator, entry):
        MeoofEntity.__init__(self, coordinator, entry)
        Camera.__init__(self)
        self._attr_unique_id = entry.entry_id + "-camera"

    @property
    def is_on(self):
        return bool((self.coordinator.data or {}).get("status", {}).get("camera_live", True))

    async def async_camera_image(self, width=None, height=None):
        return await self.coordinator.client.camera_image()

    async def handle_async_mjpeg_stream(self, request):
        await self.coordinator.client.acquire_camera()
        response = web.StreamResponse(headers={
            "Content-Type": "multipart/x-mixed-replace; boundary=frame",
            "Cache-Control": "no-cache",
        })
        await response.prepare(request)
        sequence = -1
        try:
            while True:
                frame, sequence = await self.coordinator.client.wait_camera_frame(sequence, 15)
                if frame:
                    await response.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
        except (ConnectionError, asyncio.CancelledError, asyncio.TimeoutError):
            pass
        finally:
            await self.coordinator.client.release_camera()
        return response

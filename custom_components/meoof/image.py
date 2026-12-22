from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity

from .const import DOMAIN
from .entity import MeoofEntity


def _event_datetime(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        MeoofPendingReviewImage(coordinator, entry),
        MeoofLatestEatingImage(coordinator, entry),
        *(MeoofProfileSampleImage(coordinator, entry, index)
          for index in range(10)),
    ])


class MeoofSnapshotImage(MeoofEntity, ImageEntity):
    _attr_content_type = "image/jpeg"

    def __init__(self, coordinator, entry):
        MeoofEntity.__init__(self, coordinator, entry)
        ImageEntity.__init__(self, coordinator.hass)

    @property
    def available(self):
        return super().available and self.image_last_updated is not None


class MeoofPendingReviewImage(MeoofSnapshotImage):
    _attr_name = "最新待分类截图"
    _attr_icon = "mdi:paw"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = entry.entry_id + "-pending-review-camera"

    @property
    def _latest(self):
        pending = (self.coordinator.data or {}).get("pets", {}).get(
            "pending_review", [])
        return pending[-1] if pending else {}

    @property
    def extra_state_attributes(self):
        pending = (self.coordinator.data or {}).get("pets", {}).get(
            "pending_review", [])
        latest = pending[-1] if pending else {}
        return {"pending_count": len(pending),
                "event_id": latest.get("event_id"),
                "event_time": latest.get("time")}

    @property
    def entity_picture(self):
        snapshot = self._latest.get("snapshot")
        if not snapshot:
            return None
        return self.coordinator.client.pet_profiles.snapshot_url(snapshot)

    @property
    def image_last_updated(self):
        return _event_datetime(self._latest.get("time"))

    def image(self):
        return self.coordinator.client.pet_profiles.latest_pending_image()


class MeoofLatestEatingImage(MeoofSnapshotImage):
    _attr_name = "最近进食截图"
    _attr_icon = "mdi:paw"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = entry.entry_id + "-latest-eating-camera"

    @property
    def _latest(self):
        return ((self.coordinator.data or {}).get("pets", {}).get("latest")
                or {})

    @property
    def extra_state_attributes(self):
        latest = self._latest
        return {"pet": latest.get("pet"), "event_time": latest.get("time"),
                "meoof_card_role": "latest_eating_camera"}

    @property
    def entity_picture(self):
        snapshot = self._latest.get("snapshot")
        if not snapshot:
            return None
        return self.coordinator.client.pet_profiles.snapshot_url(snapshot)

    @property
    def image_last_updated(self):
        return _event_datetime(self._latest.get("time"))

    def image(self):
        return self.coordinator.client.pet_profiles.latest_valid_image()


class MeoofProfileSampleImage(MeoofSnapshotImage):
    _attr_icon = "mdi:image-multiple"

    def __init__(self, coordinator, entry, index):
        super().__init__(coordinator, entry)
        self._index = index
        self._attr_name = f"档案样本 {index + 1}"
        self._attr_unique_id = f"{entry.entry_id}-profile-sample-{index + 1}"

    @property
    def extra_state_attributes(self):
        return {"pet": self.coordinator.client.pet_name,
                "sample_number": self._index + 1}

    @property
    def entity_picture(self):
        return self.coordinator.client.pet_profiles.profile_sample_url(
            self.coordinator.client.pet_name, self._index)

    @property
    def image_last_updated(self):
        return self.coordinator.client.pet_profiles.profile_sample_updated(
            self.coordinator.client.pet_name, self._index)

    def image(self):
        image, _ = self.coordinator.client.pet_profiles.profile_sample(
            self.coordinator.client.pet_name, self._index)
        return image

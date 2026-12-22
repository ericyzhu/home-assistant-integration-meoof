from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

# Official App device identifiers (AddDeviceKt.getDeviceUnnity / getDeviceName).
UNIT_TYPE_MODELS = {
    "meoof_u56": "meoof_Feeder W1",
    "meoof_u56v": "meoof_Feeder C1",
    "meoof_u66": "meoof_Feeder W2",
    "meoof_u66v": "meoof_Feeder C2",
}
UNIT_TYPE_TRANSLATION_KEYS = {
    "meoof_u56": "mousse_feeder",
    "meoof_u56v": "mousse_feeder",
    "meoof_u66": "swissroll_feeder",
    "meoof_u66v": "swissroll_feeder",
}


class MeoofEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator)
        unit_type = (getattr(coordinator.client, "unit_type", "") or "").strip()
        key = unit_type.lower()
        device_info = dict(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="Meoof",
            model=UNIT_TYPE_MODELS.get(key, unit_type or "UNKNOWN"),
        )
        if key in UNIT_TYPE_TRANSLATION_KEYS:
            device_info["translation_key"] = UNIT_TYPE_TRANSLATION_KEYS[key]
        else:
            device_info["name"] = "Meoof Pet Feeder "
        self._attr_device_info = DeviceInfo(**device_info)

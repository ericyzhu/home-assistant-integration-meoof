from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass

from .const import DOMAIN
from .entity import MeoofEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        MeoofOnline(coordinator, entry),
        MeoofStatusBinary(coordinator, entry, "powered", "供电状态", "mdi:power-plug"),
        MeoofStatusBinary(coordinator, entry, "left_bin_food", "左仓有粮", "mdi:bowl-mix"),
        MeoofStatusBinary(coordinator, entry, "low_food", "余粮不足", "mdi:grain"),
        MeoofStatusBinary(coordinator, entry, "food_blocked", "出粮堵塞", "mdi:alert-circle"),
        MeoofStatusBinary(coordinator, entry, "child_lock", "童锁", "mdi:lock"),
        MeoofStatusBinary(coordinator, entry, "voice_enabled", "设备声音", "mdi:volume-high"),
        MeoofStatusBinary(coordinator, entry, "led_enabled", "指示灯", "mdi:led-on"),
        MeoofStatusBinary(coordinator, entry, "camera_live", "实时监控开启", "mdi:cctv"),
        MeoofStatusBinary(coordinator, entry, "power_save", "省电模式", "mdi:leaf"),
        MeoofStatusBinary(coordinator, entry, "feed_voice", "出粮语音", "mdi:account-voice"),
    ]
    if not coordinator.client.single_bin:
        entities.append(MeoofStatusBinary(
            coordinator, entry, "right_bin_food", "右仓有粮", "mdi:bowl-mix"))
    async_add_entities(entities)


class MeoofStatusBinary(MeoofEntity, BinarySensorEntity):
    def __init__(self, coordinator, entry, key, name, icon):
        super().__init__(coordinator, entry)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = entry.entry_id + "-" + key
        if key in ("left_bin_food", "right_bin_food", "low_food"):
            self._attr_translation_key = key

    @property
    def is_on(self):
        return bool((self.coordinator.data or {}).get("status", {}).get(self._key))


class MeoofOnline(MeoofEntity, BinarySensorEntity):
    _attr_name = "连接状态"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = entry.entry_id + "-online"

    @property
    def is_on(self):
        return bool(self.coordinator.data and self.coordinator.data.get("ok"))

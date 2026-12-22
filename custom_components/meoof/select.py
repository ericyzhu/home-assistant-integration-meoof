from homeassistant.components.select import SelectEntity

from .const import DOMAIN
from .entity import MeoofEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MeoofReviewPetSelect(coordinator, entry)])


class MeoofReviewPetSelect(MeoofEntity, SelectEntity):
    _attr_name = "待分类宠物选择"
    _attr_icon = "mdi:paw"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_unique_id = entry.entry_id + "-review-pet-select"
        profiles = list((coordinator.data or {}).get("pets", {}).get("profiles", {}))
        if profiles and coordinator.client.pet_name not in profiles:
            coordinator.client.pet_name = profiles[0]

    @property
    def options(self):
        return list((self.coordinator.data or {}).get("pets", {}).get("profiles", {}))

    @property
    def current_option(self):
        selected = self.coordinator.client.pet_name
        options = self.options
        return selected if selected in options else (options[0] if options else None)

    async def async_select_option(self, option):
        if option not in self.options:
            raise ValueError("宠物档案不存在")
        self.coordinator.client.pet_name = option
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

"""Pause the Fotofeld service (no USB, inbox or phone work) from Home Assistant."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import FotofeldError
from .coordinator import FotofeldConfigEntry
from .entity import FotofeldEntity
from .update import update_coordinator


async def async_setup_entry(hass: HomeAssistant, entry: FotofeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list[SwitchEntity] = [PausedSwitch(entry)]
    coord = update_coordinator(hass, entry)
    if coord.data is None:
        await coord.async_refresh()
    if coord.data:
        entities.append(AutoUpdateSwitch(entry, coord))
    async_add_entities(entities)


class AutoUpdateSwitch(FotofeldEntity, SwitchEntity):
    """Install new versions at night (3 to 5) when nothing is running. Off unless turned on."""

    _attr_translation_key = "auto_update"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: FotofeldConfigEntry, coord) -> None:
        super().__init__(entry, "auto_update")
        self._upd = coord
        self._api = entry.runtime_data.api

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._upd.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return bool((self._upd.data or {}).get("auto"))

    async def _set(self, on: bool) -> None:
        try:
            await self._api.update_action({"action": "auto", "on": on})
        except FotofeldError as err:
            raise HomeAssistantError(str(err)) from err
        await self._upd.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class PausedSwitch(FotofeldEntity, SwitchEntity):
    _attr_translation_key = "paused"

    def __init__(self, entry: FotofeldConfigEntry) -> None:
        super().__init__(entry, "paused")
        self._api = entry.runtime_data.api

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.get("paused"))

    async def _set(self, action: str) -> None:
        try:
            await self._api.action(action)
        except FotofeldError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set("pause")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set("resume")

"""Updates of the Fotofeld server and of Fotofeld Vision, installed by the server itself from GitHub."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator, UpdateFailed

from .api import FotofeldError, FotofeldNotFound
from .coordinator import FotofeldConfigEntry
from .entity import FotofeldEntity

_LOGGER = logging.getLogger(__name__)


def update_coordinator(hass: HomeAssistant, entry: FotofeldConfigEntry) -> DataUpdateCoordinator:
    """One coordinator for /api/update per server, shared by the update entities and the automatic-update switch."""
    data = entry.runtime_data
    coord = data.update_coordinator
    if coord is None:
        api = data.api

        async def _fetch() -> dict:
            try:
                return await api.update_status()
            except FotofeldNotFound:
                return {}                      # a Fotofeld older than 1.9: no updates from Home Assistant
            except FotofeldError as err:
                raise UpdateFailed(str(err)) from err

        coord = DataUpdateCoordinator(hass, _LOGGER, config_entry=entry, name="Fotofeld updates",
                                      update_method=_fetch, update_interval=timedelta(minutes=5))
        data.update_coordinator = coord
    return coord


async def async_setup_entry(hass: HomeAssistant, entry: FotofeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coord = update_coordinator(hass, entry)
    await coord.async_config_entry_first_refresh()
    if not coord.data:
        return
    async_add_entities([FotofeldUpdate(entry, coord, "server"), FotofeldUpdate(entry, coord, "vision")])


class FotofeldUpdate(FotofeldEntity, UpdateEntity):
    """The Fotofeld server (update_server) or Fotofeld Vision (update_vision)."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_supported_features = UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES

    def __init__(self, entry: FotofeldConfigEntry, coord: DataUpdateCoordinator, what: str) -> None:
        super().__init__(entry, f"update_{what}")
        self._what = what
        self._upd = coord
        self._api = entry.runtime_data.api
        self._attr_translation_key = f"update_{what}"
        self._attr_title = "Fotofeld" if what == "server" else "Fotofeld Vision"
        self._attr_release_url = "https://github.com/Sanfeld/photo-organizer/releases/tag/" + what

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._upd.async_add_listener(self.async_write_ha_state))

    @property
    def _d(self) -> dict:
        return self._upd.data or {}

    @property
    def available(self) -> bool:
        return self._upd.last_update_success and (self._what == "server" or bool(self._d.get("visionCurrent")))

    @property
    def installed_version(self) -> str | None:
        return (self._d.get("current") if self._what == "server" else self._d.get("visionCurrent")) or None

    @property
    def latest_version(self) -> str | None:
        latest = self._d.get("latest") if self._what == "server" else self._d.get("visionLatest")
        return latest or self.installed_version

    @property
    def in_progress(self) -> bool:
        state = str(self._d.get("state") or "")
        return bool(state) and (("Vision" in state) == (self._what == "vision"))

    def release_notes(self) -> str | None:
        if self._what != "server":
            return None
        notes = self._d.get("notes") or ""
        problem = self._d.get("error") or ""
        return "\n\n".join(x for x in (notes, problem) if x) or None

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        try:
            await self._api.update_action({"action": "install" if self._what == "server" else "install-vision"})
        except FotofeldError as err:
            raise HomeAssistantError(str(err)) from err
        await self._upd.async_request_refresh()

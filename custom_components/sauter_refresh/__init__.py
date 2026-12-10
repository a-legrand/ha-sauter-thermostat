"""Ask Sauter (Overkiz / Cozytouch) heaters to report their current states.

Changes made on the heater itself are not pushed to the Cozytouch cloud until
something asks the heater to report. This service sends the heater's refresh
commands through the client already opened by the Overkiz integration, so the
Overkiz integration picks the new states up through its usual event polling.
"""

from collections import defaultdict
import logging

from pyoverkiz.models import Action, Command
import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.typing import ConfigType

DOMAIN = "sauter_refresh"
OVERKIZ_DOMAIN = "overkiz"

_LOGGER = logging.getLogger(__name__)

REFRESH_COMMANDS = (
    "refreshComfortTemperature",
    "refreshEcoTemperature",
    "refreshEffectiveTemperatureSetpoint",
    "refreshHeatingLevel",
    "refreshOperatingMode",
    "refreshCurrentWorkingRate",
)

SERVICE_REFRESH = "refresh"
SERVICE_SCHEMA = vol.Schema({vol.Required("entity_id"): cv.entity_ids})

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the refresh service."""

    async def async_refresh(call: ServiceCall) -> None:
        registry = er.async_get(hass)
        device_urls_by_entry: dict[str, list[str]] = defaultdict(list)

        for entity_id in call.data["entity_id"]:
            entity = registry.async_get(entity_id)
            if entity is None or entity.platform != OVERKIZ_DOMAIN:
                raise ServiceValidationError(f"{entity_id} is not an Overkiz entity")
            # Overkiz uses the device URL as unique_id for the main entity.
            device_urls_by_entry[entity.config_entry_id].append(entity.unique_id)

        for entry_id, device_urls in device_urls_by_entry.items():
            entry = hass.config_entries.async_get_entry(entry_id)
            runtime_data = getattr(entry, "runtime_data", None) if entry else None
            if runtime_data is None:
                raise HomeAssistantError(f"Overkiz entry {entry_id} is not loaded")
            client = runtime_data.coordinator.client

            actions = [
                Action(
                    device_url=device_url,
                    commands=[Command(name=name) for name in REFRESH_COMMANDS],
                )
                for device_url in device_urls
            ]
            try:
                await client.execute_action_group(
                    actions=actions, label="Home Assistant - sauter_refresh"
                )
            except Exception as err:
                raise HomeAssistantError(f"Refresh failed: {err}") from err
            _LOGGER.debug("Refresh sent for %s", device_urls)

    hass.services.async_register(
        DOMAIN, SERVICE_REFRESH, async_refresh, schema=SERVICE_SCHEMA
    )
    return True

"""Single-setpoint thermostat on top of an Overkiz Sauter heater.

In auto mode the Overkiz climate entity shows the effective setpoint and its
slider sets a temporary override. This entity shows and sets the comfort
setpoint instead; the heater keeps applying its own eco reduction.
"""

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    ATTR_PRESET_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    PLATFORM_SCHEMA as CLIMATE_PLATFORM_SCHEMA,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    CONF_NAME,
    CONF_UNIQUE_ID,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .const import DOMAIN, SERVICE_REFRESH

_LOGGER = logging.getLogger(__name__)

CONF_HEATER = "heater"
CONF_COMFORT = "comfort"

# Allow a newer request to supersede one still waiting in its debounce.
PARALLEL_UPDATES = 0

# Only the last value of a burst of slider moves is sent to the cloud.
DEBOUNCE_SECONDS = 2
# Show the requested value until the heater confirms it, at most this long.
CONFIRM_TIMEOUT_SECONDS = 60

# The heater reports its new effective setpoint only when asked.
REFRESH_DELAY_SECONDS = 10

PLATFORM_SCHEMA = CLIMATE_PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_NAME): cv.string,
        vol.Required(CONF_UNIQUE_ID): cv.string,
        vol.Required(CONF_HEATER): cv.entity_domain(CLIMATE_DOMAIN),
        vol.Required(CONF_COMFORT): cv.entity_domain(NUMBER_DOMAIN),
    }
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up a thermostat."""
    async_add_entities([SauterThermostat(config)])


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _auto_level(
    preset: str | None, comfort: float | None, effective: float | None
) -> str:
    """Name the level the heater applies in auto mode.

    The Overkiz preset lags by up to an hour, whereas the effective setpoint is
    pushed as it changes: deduce the comfort and eco steps from the latter.
    """
    if preset == "frost_protection":
        return "Hors gel"
    if preset == "boost":
        return "Boost"
    if comfort is None or effective is None:
        return "Auto"
    reduction = comfort - effective
    if reduction < 1:
        return "Confort"
    if reduction < 2:
        return "Confort -1"
    if reduction < 3:
        return "Confort -2"
    return "Éco"


class SauterThermostat(ClimateEntity):
    """Thermostat exposing the comfort setpoint as its only temperature."""

    _unrecorded_attributes = frozenset({"custom_ui_more_info"})
    _attr_should_poll = False
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_min_temp = 7
    _attr_max_temp = 28
    _attr_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )

    def __init__(self, config: ConfigType) -> None:
        """Initialize the thermostat."""
        self._attr_name = config[CONF_NAME]
        self._attr_unique_id = config[CONF_UNIQUE_ID]
        self._heater = config[CONF_HEATER]
        self._comfort = config[CONF_COMFORT]
        self._requested: float | None = None
        self._request_id = 0
        self._cancel_timeout = None
        self._cancel_refresh = None

    async def async_added_to_hass(self) -> None:
        """Follow the Overkiz entities."""
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self._heater, self._comfort], self._async_source_changed
            )
        )
        self.async_on_remove(self._clear_timeout)
        self.async_on_remove(self._clear_refresh)
        self._update_from_sources()

    @callback
    def _async_source_changed(self, event: Event[EventStateChangedData]) -> None:
        self._update_from_sources()
        self.async_write_ha_state()

    @callback
    def _update_from_sources(self) -> None:
        heater = self.hass.states.get(self._heater)
        comfort = self.hass.states.get(self._comfort)
        self._attr_available = heater is not None and heater.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )
        if not self._attr_available:
            return

        attributes = heater.attributes
        self._attr_hvac_mode = HVACMode(heater.state)
        action = attributes.get(ATTR_HVAC_ACTION)
        self._attr_hvac_action = HVACAction(action) if action else None
        self._attr_native_current_temperature = attributes.get(ATTR_CURRENT_TEMPERATURE)

        effective = attributes.get(ATTR_TEMPERATURE)
        comfort_setpoint = _as_float(comfort.state) if comfort else None
        manual = self._attr_hvac_mode == HVACMode.HEAT
        actual = effective if manual else comfort_setpoint

        if self._requested is not None and actual == self._requested:
            self._forget_request()
        self._attr_native_target_temperature = (
            self._requested if self._requested is not None else actual
        )

        if self._attr_hvac_mode == HVACMode.AUTO:
            level = _auto_level(
                attributes.get(ATTR_PRESET_MODE), comfort_setpoint, effective
            )
        elif manual:
            level = "Manuel"
        else:
            level = "Arrêt"
        self._attr_extra_state_attributes = {
            "niveau": level,
            "consigne_effective": effective,
            "custom_ui_more_info": "sauter-more-info",
        }

    @callback
    def _clear_timeout(self) -> None:
        if self._cancel_timeout:
            self._cancel_timeout()
            self._cancel_timeout = None

    @callback
    def _clear_refresh(self) -> None:
        if self._cancel_refresh:
            self._cancel_refresh()
            self._cancel_refresh = None

    async def _async_refresh_heater(self, _now: Any) -> None:
        self._cancel_refresh = None
        try:
            await self.hass.services.async_call(
                DOMAIN,
                SERVICE_REFRESH,
                {ATTR_ENTITY_ID: [self._heater]},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not refresh %s: %s", self._heater, err)

    @callback
    def _forget_request(self) -> None:
        self._requested = None
        self._clear_timeout()

    @callback
    def _async_request_expired(self, _now: Any) -> None:
        self._cancel_timeout = None
        self._requested = None
        self._update_from_sources()
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the comfort setpoint, or the manual setpoint in heat mode."""
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(hvac_mode)
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return

        self._request_id += 1
        request_id = self._request_id
        self._clear_timeout()
        self._clear_refresh()
        self._requested = temperature
        self._attr_native_target_temperature = temperature
        self.async_write_ha_state()

        await asyncio.sleep(DEBOUNCE_SECONDS)
        if request_id != self._request_id:
            return

        if (hvac_mode or self._attr_hvac_mode) == HVACMode.HEAT:
            domain, service = CLIMATE_DOMAIN, SERVICE_SET_TEMPERATURE
            data = {ATTR_ENTITY_ID: self._heater, ATTR_TEMPERATURE: temperature}
        else:
            domain, service = NUMBER_DOMAIN, SERVICE_SET_VALUE
            data = {ATTR_ENTITY_ID: self._comfort, ATTR_VALUE: temperature}
        try:
            await self.hass.services.async_call(
                domain, service, data, blocking=True, context=self._context
            )
        except Exception:
            if request_id == self._request_id:
                self._forget_request()
                self._update_from_sources()
                self.async_write_ha_state()
            raise

        if request_id != self._request_id:
            return
        self._cancel_refresh = async_call_later(
            self.hass, REFRESH_DELAY_SECONDS, self._async_refresh_heater
        )
        if self._requested is not None:
            self._cancel_timeout = async_call_later(
                self.hass, CONFIRM_TIMEOUT_SECONDS, self._async_request_expired
            )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Forward the mode to the heater."""
        await self.hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_HVAC_MODE,
            {ATTR_ENTITY_ID: self._heater, ATTR_HVAC_MODE: hvac_mode},
            blocking=True,
            context=self._context,
        )

    async def async_turn_on(self) -> None:
        """Resume the heater's own program."""
        await self.async_set_hvac_mode(HVACMode.AUTO)

    async def async_turn_off(self) -> None:
        """Turn the heater off."""
        await self.async_set_hvac_mode(HVACMode.OFF)

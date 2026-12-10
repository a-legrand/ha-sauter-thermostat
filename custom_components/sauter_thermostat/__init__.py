"""Single-setpoint thermostats on top of Overkiz Sauter heaters."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

DOMAIN = "sauter_thermostat"
CARD_FEATURE_URL = f"/{DOMAIN}/card-feature.js"

CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card feature that shows the internal setpoint."""
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_FEATURE_URL, str(Path(__file__).parent / "card-feature.js"), False
            )
        ]
    )
    add_extra_js_url(hass, f"{CARD_FEATURE_URL}?v={integration.version}")
    return True

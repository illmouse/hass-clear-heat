"""Serve the scoped native-flow field-help extension."""

from hashlib import sha256
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig


async def async_setup_frontend(hass):
    """Register once during integration setup, before config/options render."""
    path = Path(__file__).parent / "frontend" / "flow-help.js"
    digest = await hass.async_add_executor_job(
        lambda: sha256(path.read_bytes()).hexdigest()[:12]
    )
    url = f"/clear_heat/flow-help-{digest}.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(path), True)]
    )
    add_extra_js_url(hass, url)

"""Download diagnostics for the inverter's Modbus polling."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Report Modbus health without including addresses of devices or register values."""
    coordinator = entry.runtime_data
    completed_at = coordinator.last_poll_completed_at
    return {
        "last_poll_completed_at": completed_at.isoformat() if completed_at else None,
        "last_poll_duration_seconds": coordinator.last_poll_duration_seconds,
        "fast_poll_interval_seconds": coordinator.fast_poll_interval,
        "slow_poll_interval_seconds": coordinator.slow_poll_interval,
        "timeout_count": coordinator.timeout_count,
        "blocks": coordinator.modbus_block_diagnostics(),
    }

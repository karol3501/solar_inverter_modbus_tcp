from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import ceil

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from modbus_connection import ModbusUnit

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

_READ_RETRIES = 2
_WRITE_RETRIES = 2
_RETRY_DELAY = 0.5
_INTER_REQUEST_DELAY = 0.25


def _i16(value: int) -> int:
    value = int(value)
    return value - 0x10000 if value & 0x8000 else value


def _i32(hi: int, lo: int) -> int:
    raw = ((int(hi) & 0xFFFF) << 16) | (int(lo) & 0xFFFF)
    return raw - 0x100000000 if raw & 0x80000000 else raw


def _u32(hi: int, lo: int) -> int:
    return ((int(hi) & 0xFFFF) << 16) | (int(lo) & 0xFFFF)


def _u64(w0: int, w1: int, w2: int, w3: int) -> int:
    return (
        (int(w0) << 48)
        | (int(w1) << 32)
        | (int(w2) << 16)
        | int(w3)
    )


def _put_block(data: dict[str, object], values: list[int], start: int) -> None:
    for offset, value in enumerate(values):
        key = f"r{start + offset}"
        data[f"{key}_raw"] = int(value)
        data[key] = int(value)


def _is_connection_error(error: Exception) -> bool:
    text = str(error).lower()
    return isinstance(error, TimeoutError) or "timeout" in text or "connection" in text


@dataclass
class ModbusBlock:
    """Schedule and freshness of one bounded Modbus read."""

    function: str
    address: int
    count: int
    interval: int
    slow: bool = False
    last_attempt_at: float | None = None
    last_success_at: float | None = None
    last_read: datetime | None = None
    problem: str | None = None
    status: str = "not_read"
    stale_after_seconds: int = 0

    def complete_poll(self, finished: float, poll_duration: int) -> None:
        """Evaluate the last value against the completed cycle's time budget."""
        self.stale_after_seconds = max(30, 2 * self.interval) + poll_duration
        if self.last_success_at is None:
            self.status = "not_read"
            return
        if self.problem is None and finished - self.last_success_at >= self.stale_after_seconds:
            self.problem = "overdue"
        self.status = "stale" if self.problem else "fresh"


class SolarInverterCoordinator(DataUpdateCoordinator[dict[str, object]]):
    """Poll telemetry used by the Modbus integration."""

    def __init__(
        self,
        hass: HomeAssistant,
        unit: ModbusUnit,
        entry_id: str,
        update_interval: int = 10,
        debug_logging: bool = False,
        enable_generator: bool = False,
        enable_ev_charger: bool = False,
        ev_chargers: list[int] | tuple[int, ...] | None = None,
        export_limit_watts: int = 1000,
        inverter_rated_power_watts: int = 10000,
        ev_charger_rated_power_kw: float = 11.0,
    ) -> None:
        self.unit = unit
        self.entry_id = entry_id
        self.debug_logging = debug_logging
        self.enable_generator = enable_generator
        self.enable_ev_charger = enable_ev_charger
        self.ev_chargers = None if ev_chargers is None else tuple(
            charger for charger in (int(charger) for charger in ev_chargers) if charger == 1
        )
        self.export_limit_watts = int(export_limit_watts)
        self.inverter_rated_power_watts = int(inverter_rated_power_watts)
        self.ev_charger_rated_power_kw = float(ev_charger_rated_power_kw)
        self.modbus_lock = asyncio.Lock()
        self._last_data: dict[str, object] = {}
        self._successful_requests = 0
        self._failed_requests = 0
        self.last_successful_read: datetime | None = None
        self.response_time_ms: float | None = None
        self.timeout_count = 0
        self.fast_poll_interval = update_interval
        self.slow_poll_interval = max(60, 2 * update_interval)
        self.backup_power_sample: tuple[datetime, int] | None = None
        self._blocks: list[ModbusBlock] = []
        self._block_indices_by_address: dict[int, int] = {}
        self.last_poll_completed_at: datetime | None = None
        self.last_poll_duration_seconds: float | None = None
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(seconds=update_interval))

    async def async_modbus_request(self, method: str, *args):
        """Measure actual requests, counting each timeout including retries."""
        started = time.monotonic()
        try:
            result = await getattr(self.unit, method)(*args)
        except Exception as err:
            if isinstance(err, TimeoutError) or "timeout" in str(err).lower():
                self.timeout_count += 1
            raise
        self.response_time_ms = round((time.monotonic() - started) * 1000, 1)
        if method.startswith("read_") and len(result) == args[1]:
            self.last_successful_read = datetime.now(UTC)
        return result

    def _debug(self, message: str, *args: object) -> None:
        if self.debug_logging:
            _LOGGER.debug(message, *args)

    async def _read(self, function: str, address: int, count: int) -> list[int]:
        last_error: Exception | None = None
        end = address + count - 1
        method = "read_input_registers" if function == "FC04" else "read_holding_registers"
        for attempt in range(1, _READ_RETRIES + 1):
            started = time.monotonic()
            self._debug("MODBUS READ | %s | address=%s | count=%s | range=%s-%s | attempt=%s/%s", function, address, count, address, end, attempt, _READ_RETRIES)
            try:
                values = await self.async_modbus_request(method, address, count)
                if len(values) != count:
                    raise UpdateFailed(f"{function} read {address}-{end} returned {len(values)} registers, expected {count}")
                result = [int(value) for value in values]
                self._debug("MODBUS RESPONSE | %s | range=%s-%s | registers=%s | duration=%.3fs | values=%s", function, address, end, len(result), time.monotonic() - started, result)
                await asyncio.sleep(_INTER_REQUEST_DELAY)
                return result
            except Exception as err:  # noqa: BLE001
                last_error = err
                duration = time.monotonic() - started
                if _is_connection_error(err):
                    try:
                        await self.unit.disconnect()
                    except Exception as disconnect_err:  # noqa: BLE001
                        _LOGGER.debug("MODBUS DISCONNECT FAILED | error=%s", disconnect_err)
                if attempt < _READ_RETRIES:
                    _LOGGER.warning("MODBUS READ RETRY | %s | address=%s | count=%s | range=%s-%s | attempt=%s/%s | duration=%.3fs | error=%s", function, address, count, address, end, attempt, _READ_RETRIES, duration, err)
                    await asyncio.sleep(_RETRY_DELAY)
                else:
                    _LOGGER.error("MODBUS READ FAILED | %s | address=%s | count=%s | range=%s-%s | attempts=%s | duration=%.3fs | error=%s", function, address, count, address, end, _READ_RETRIES, duration, err)
        assert last_error is not None
        raise last_error

    async def _read_input(self, address: int, count: int) -> list[int]:
        return await self._read("FC04", address, count)

    async def _read_holding(self, address: int, count: int) -> list[int]:
        return await self._read("FC03", address, count)

    def async_set_updated_data(self, data: dict[str, object]) -> None:
        """Keep the fallback cache consistent with control updates and rollbacks."""
        self._last_data = data.copy()
        super().async_set_updated_data(data)

    async def async_write_register(self, address: int, value: int) -> None:
        """Recover an unacknowledged single-register write before retrying FC16."""
        if getattr(self, "_single_write_uses_fc16", False):
            await self.async_write_registers(address, [value])
            return
        await asyncio.sleep(_INTER_REQUEST_DELAY)
        try:
            await self.async_modbus_request("write_register", address, value)
            return
        except Exception as err:
            if not _is_connection_error(err):
                raise
            _LOGGER.warning(
                "MODBUS SINGLE WRITE RECOVERY | address=%s | value=%s | error=%s",
                address, value, err,
            )
            try:
                await self.unit.disconnect()
            except Exception as disconnect_err:  # noqa: BLE001
                _LOGGER.debug("MODBUS DISCONNECT FAILED AFTER WRITE | error=%s", disconnect_err)

        # A lost acknowledgement can still mean the inverter applied the value.
        try:
            values = await self._read_holding(address, 1)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("MODBUS WRITE RECOVERY READ FAILED | address=%s | error=%s", address, err)
        else:
            if values == [value]:
                return

        _LOGGER.warning("MODBUS WRITE FALLBACK | FC16 | address=%s | value=%s", address, value)
        await self.async_write_registers(address, [value])
        self._single_write_uses_fc16 = True

    async def async_write_registers(self, address: int, values: list[int]) -> None:
        """Write holding registers and recover once from a broken connection."""
        last_error: Exception | None = None
        for attempt in range(1, _WRITE_RETRIES + 1):
            try:
                await asyncio.sleep(_INTER_REQUEST_DELAY)
                await self.async_modbus_request("write_registers", address, values)
                return
            except Exception as err:
                last_error = err
                if not _is_connection_error(err):
                    raise
                try:
                    await self.unit.disconnect()
                except Exception as disconnect_err:  # noqa: BLE001
                    _LOGGER.debug(
                        "MODBUS DISCONNECT FAILED AFTER MULTI-REGISTER WRITE | error=%s",
                        disconnect_err,
                    )
                # Verify before repeating a write whose acknowledgement was lost.
                try:
                    actual = await self._read_holding(address, len(values))
                except Exception as read_err:  # noqa: BLE001
                    _LOGGER.debug("MODBUS WRITE RECOVERY READ FAILED | address=%s | error=%s", address, read_err)
                else:
                    if actual == values:
                        return
                if attempt < _WRITE_RETRIES:
                    _LOGGER.warning(
                        "MODBUS MULTI-REGISTER WRITE RETRY | address=%s | count=%s | "
                        "attempt=%s/%s | error=%s",
                        address,
                        len(values),
                        attempt,
                        _WRITE_RETRIES,
                        err,
                    )
                    await asyncio.sleep(_RETRY_DELAY)
        assert last_error is not None
        raise last_error

    async def _async_update_data(self) -> dict[str, object]:
        async with self.modbus_lock:
            started = time.monotonic()
            try:
                data = await self._async_update_data_locked()
            except Exception as err:
                if isinstance(err, UpdateFailed) and not self.last_update_success:
                    # Home Assistant skips listener notifications on repeated coordinator failures.
                    self.async_update_listeners()
                _LOGGER.exception("MODBUS UPDATE FAILED | entry_id=%s", self.entry_id)
                raise
            self._last_data = data.copy()
            self._debug("MODBUS UPDATE SUCCESS | successful=%s | failed=%s | duration=%.3fs", self._successful_requests, self._failed_requests, time.monotonic() - started)
            return data

    async def _async_prepare_blocks(self) -> None:
        """Keep known register ranges intact and put live telemetry first."""
        if self.enable_ev_charger and self.ev_chargers is None:
            try:
                values = await self._read_input(3200, 6)
                status, address, *serial = values
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("EV CHARGER DETECTION FAILED | charger=1 | address=3200 | error=%s", err)
                self.ev_chargers = ()
            else:
                _put_block(self._last_data, values, 3200)
                self.ev_chargers = (1,) if status == 1 and 1 <= address <= 247 and any(serial) else ()
            _LOGGER.info("EV CHARGER DETECTION | detected=%s", list(self.ev_chargers))

        fast_input = [
            (0, 39), (45, 7), (62, 15), (81, 3), (91, 4),
            (1022, 4), (1046, 4), (1078, 6),
        ]
        if self.enable_generator:
            fast_input.append((103, 9))

        slow_input = [(113, 3), (201, 1), (1060, 1), (2000, 70), (2100, 36)]
        slow_holding = [(259, 1), (306, 4), (4300, 8)]
        if self.enable_ev_charger and 1 in (self.ev_chargers or ()):
            fast_input.append((3200, 25))
            slow_holding.append((4700, 5))

        # The existing 4446 block includes the live peak meter power at 4447.
        self._blocks = [
            *(
                ModbusBlock("FC04", start, count, self.fast_poll_interval)
                for start, count in fast_input
            ),
            ModbusBlock("FC03", 4446, 15, self.fast_poll_interval),
            *(
                ModbusBlock("FC04", start, count, self.slow_poll_interval, slow=True)
                for start, count in slow_input
            ),
            *(
                ModbusBlock("FC03", start, count, self.slow_poll_interval, slow=True)
                for start, count in slow_holding
            ),
        ]
        self._block_indices_by_address = {
            address: index
            for index, block in enumerate(self._blocks)
            for address in range(block.address, block.address + block.count)
        }

    def measurement_status(self, *addresses: int) -> str:
        """Combine freshness across the blocks required by one measurement."""
        indices = (self._block_indices_by_address.get(address) for address in addresses)
        statuses = {
            self._blocks[index].status if index is not None else "not_read"
            for index in indices
        }
        if "not_read" in statuses:
            return "not_read"
        return "stale" if "stale" in statuses else "fresh"

    def modbus_block_diagnostics(self, *, stale_only: bool = False) -> dict[str, dict[str, object]]:
        """Report block health without exposing actual register values or connection details."""
        result = {}
        for block in self._blocks:
            if stale_only and block.status == "fresh":
                continue
            end = block.address + block.count - 1
            result[f"{block.function} {block.address}-{end}"] = {
                "poll_group": "slow" if block.slow else "fast",
                "interval_seconds": block.interval,
                "stale_after_seconds": block.stale_after_seconds,
                "status": block.status,
                "last_successful_read": block.last_read.isoformat() if block.last_read else None,
                "problem": block.problem,
            }
        return result

    @property
    def stale_block_count(self) -> int:
        return sum(block.status != "fresh" for block in self._blocks)

    async def _async_update_data_locked(self) -> dict[str, object]:
        if not self._blocks:
            await self._async_prepare_blocks()
        started = time.monotonic()
        # A cancelled or in-flight read must not change the last published block health.
        blocks = [replace(block) for block in self._blocks]
        due = [
            block for block in blocks
            if not block.slow or block.last_attempt_at is None
            or started - block.last_attempt_at >= block.interval
        ]
        data: dict[str, object] = self._last_data.copy()
        self._successful_requests = 0
        self._failed_requests = 0

        connection_failed = False
        backup_read_at = None
        for block in due:
            if connection_failed:
                block.problem = "skipped_after_connection_error"
                continue
            block.last_attempt_at = time.monotonic()
            read = self._read_input if block.function == "FC04" else self._read_holding
            try:
                values = await read(block.address, block.count)
                _put_block(data, values, block.address)
            except Exception as err:  # noqa: BLE001
                self._failed_requests += 1
                connection_failed = _is_connection_error(err)
                block.problem = "connection_error" if connection_failed else "read_failed"
                _LOGGER.warning(
                    "MODBUS BLOCK SKIPPED | %s | address=%s | count=%s | using last good data | error=%s",
                    block.function, block.address, block.count, err,
                )
                if connection_failed:
                    _LOGGER.warning("MODBUS CONNECTION RECOVERY | next poll will reconnect")
                continue
            block.last_success_at = time.monotonic()
            block.last_read = datetime.now(UTC)
            block.problem = None
            self._successful_requests += 1
            if block.function == "FC04" and block.address == 91:
                backup_read_at = block.last_read

        finished = time.monotonic()
        duration = finished - started
        for block in blocks:
            block.complete_poll(finished, ceil(duration))
        self._blocks = blocks
        self.last_poll_duration_seconds = round(duration, 3)
        self.last_poll_completed_at = datetime.now(UTC)

        if self._successful_requests == 0:
            self.backup_power_sample = None
            raise UpdateFailed(f"Modbus telemetry update failed: all {len(due)} scheduled requests failed or were skipped")

        if "r21_raw" in data and "r22_raw" in data:
            data["r21"] = _u32(data["r21_raw"], data["r22_raw"])

        for key, high_key, low_key in (
            ("sw_fault", "r19", "r20"),
            *((f"r{x}", f"r{x}", f"r{x + 1}") for x in (48, 50)),
            *((f"r{x}", f"r{x}", f"r{x + 1}") for x in (1078, 1080, 1082)),
            *((f"r{x}", f"r{x}", f"r{x + 1}") for x in (2000, 2022, 2024, 2026, 2028, 2030, 2040, 2048, 2056, 2064, 2066, 2068)),
        ):
            raw_high_key = f"{high_key}_raw"
            raw_low_key = f"{low_key}_raw"
            if raw_high_key in data and raw_low_key in data:
                data[key] = _i32(data[raw_high_key], data[raw_low_key])

        if all(f"r{x}" in data for x in (29, 32, 35, 38)):
            data["total_pv_power"] = sum(int(data[f"r{x}"]) for x in (29, 32, 35, 38))
        if all(f"r{x}" in data for x in (74, 75, 76)):
            data["total_inverter_power"] = sum(_i16(int(data[f"r{x}"])) for x in (74, 75, 76))
        if all(f"r{x}" in data for x in (92, 93, 94)):
            data["backup_active_power"] = sum(_i16(int(data[f"r{x}"])) for x in (92, 93, 94))
        if all(f"r{x}" in data for x in (1078, 1080, 1082)):
            data["total_grid_power"] = -sum(int(data[f"r{x}"]) for x in (1078, 1080, 1082))
        if "total_inverter_power" in data and "total_grid_power" in data:
            data["load_power"] = abs(int(data["total_inverter_power"]) + int(data["total_grid_power"]))
        if "r0" in data:
            data["work_status_text"] = {0: "Initialising", 1: "Standby", 2: "Grid Check", 3: "Initialising", 4: "Fault", 5: "Grid Off", 6: "Bypass", 7: "PV Charging Battery", 8: "Generator Mode", 9: "Island Mode"}.get(int(data["r0"]), f"Unknown ({int(data['r0'])})")
        if "r4300" in data:
            data["ems_mode"] = int(data["r4300"])
        if "r4446" in data:
            data["peak_meter_baseline_soc"] = int(data["r4446"]) // 256
            data["peak_meter_reserved_soc"] = int(data["r4446"]) % 256

        self.backup_power_sample = (
            (backup_read_at, int(data["backup_active_power"])) if backup_read_at is not None else None
        )

        return data

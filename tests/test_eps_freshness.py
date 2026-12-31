"""EPS energy only integrates distinct Modbus samples."""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from test_review_regressions import DOMAIN, load_definitions


class CoordinatorEntityStub:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def __class_getitem__(cls, item):
        return cls

    async def async_added_to_hass(self):
        pass

    def async_write_ha_state(self):
        pass

    def _handle_coordinator_update(self):
        pass


class RestoreEntityStub:
    async def async_get_last_state(self):
        return None


class EpsFreshnessTests(unittest.IsolatedAsyncioTestCase):
    async def make_counter(self, start, period):
        clock = Mock(return_value=start)
        coordinator = SimpleNamespace(
            entry_id='entry',
            backup_power_sample=None,
            update_interval=timedelta(seconds=10),
        )
        namespace = load_definitions('sensor.py', {'SolarBackupEnergySensor'}, {
            'CoordinatorEntity': CoordinatorEntityStub, 'SolarInverterCoordinator': object,
            'RestoreEntity': RestoreEntityStub, 'DOMAIN': DOMAIN,
            'dt_util': SimpleNamespace(now=clock, as_local=lambda timestamp: timestamp),
            'sensor': SimpleNamespace(
                SensorEntity=type('SensorEntity', (), {}),
                SensorDeviceClass=SimpleNamespace(ENERGY='energy'),
                SensorStateClass=SimpleNamespace(TOTAL_INCREASING='total_increasing'),
            ),
            'inverter_device_info': Mock(),
        })
        counter = namespace['SolarBackupEnergySensor'](coordinator, period)
        await counter.async_added_to_hass()
        return counter, coordinator, clock

    async def test_integrates_each_sample_once_and_skips_failed_intervals(self):
        start = datetime(2026, 12, 31, 12, tzinfo=UTC)
        counter, coordinator, _ = await self.make_counter(start, 'total')
        for offset, expected in ((0, 0), (10, 0.01), (10, 0.01)):
            coordinator.backup_power_sample = (start + timedelta(seconds=offset), 3600)
            counter._handle_coordinator_update()
            self.assertEqual(counter.native_value, expected)

        coordinator.backup_power_sample = None
        counter._handle_coordinator_update()

        for offset, expected in ((30, 0.01), (40, 0.02)):
            coordinator.backup_power_sample = (start + timedelta(seconds=offset), 3600)
            counter._handle_coordinator_update()
            self.assertEqual(counter.native_value, expected)

    async def test_daily_counter_does_not_replay_yesterdays_last_sample(self):
        start = datetime(2026, 12, 31, 23, 59, 40, tzinfo=UTC)
        counter, coordinator, clock = await self.make_counter(start, 'today')
        for offset, expected in ((0, 0), (10, 0.01)):
            coordinator.backup_power_sample = (start + timedelta(seconds=offset), 3600)
            counter._handle_coordinator_update()
            self.assertEqual(counter.native_value, expected)

        clock.return_value = start + timedelta(seconds=20)
        counter._handle_coordinator_update()
        self.assertEqual(counter.native_value, 0)

        coordinator.backup_power_sample = (start + timedelta(seconds=20), 3600)
        counter._handle_coordinator_update()
        self.assertEqual(counter.native_value, 0)

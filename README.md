# Solar Inverter Modbus TCP

Custom Home Assistant integration for solar inverters using Modbus TCP.

[![Open HACS Repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=karol3501&repository=solar_inverter_modbus_tcp&category=integration)
[![Latest Release](https://img.shields.io/github/v/release/karol3501/solar_inverter_modbus_tcp?style=flat&label=release)](https://github.com/karol3501/solar_inverter_modbus_tcp/releases)
[![HACS Validation](https://github.com/karol3501/solar_inverter_modbus_tcp/actions/workflows/hacs.yml/badge.svg)](https://github.com/karol3501/solar_inverter_modbus_tcp/actions/workflows/hacs.yml)
[![License](https://img.shields.io/github/license/karol3501/solar_inverter_modbus_tcp?style=flat)](https://github.com/karol3501/solar_inverter_modbus_tcp/blob/main/LICENSE)

## Installation via HACS

### Option 1 — One click

Click the button above:

**Open HACS Repository on My Home Assistant**

HACS will open the repository page and allow you to install the integration.

### Option 2 — Add as a custom repository

If the button does not work:

1. Open **HACS** in Home Assistant.
2. Go to **Integrations**.
3. Click the **⋮** menu in the top-right corner.
4. Select **Custom repositories**.
5. Enter:
   ```text
   https://github.com/karol3501/solar_inverter_modbus_tcp
   ```
6. Select **Integration** as the category.
7. Click **Add**.
8. Search for **Solar Inverter Modbus TCP** in HACS and install it.
9. Restart Home Assistant.

## Configuration

After installation:

1. Open **Settings → Devices & services**.
2. Click **Add Integration**.
3. Search for **Solar Inverter Modbus TCP**.
4. Enter the Modbus TCP connection parameters:
   - **Host** — IP address of the inverter
   - **Port** — normally `502`
   - **Unit ID** — Modbus slave/unit ID, normally `1`
5. Finish the setup.

Each integration entry creates its own Home Assistant device for the inverter. When EV chargers are enabled and detected, each charger is added as a separate device named `EV Charger <serial number>` and contains only its own entities.

The configured polling interval is used for live power, voltage, and connection status. Energy counters, temperatures, and most settings are polled every 60 seconds or twice the configured interval, whichever is longer. The first update reads both groups. Actual timing depends on the Modbus response time and enabled blocks.

The `modbus_status` attribute shows whether a measurement is `fresh`, `stale`, or `not_read`. During a partial poll failure, the last good value remains visible. Freshness is updated at the end of each poll. A failed or skipped read marks the affected block as stale. The age threshold is twice the block polling interval, with a minimum of 30 seconds, plus the time taken by the completed poll. A block that has never been read appears as `not_read`. A full poll failure makes the measurement entities unavailable.

The **Stale Modbus Blocks** sensor counts stale and unread blocks. Use **Download diagnostics** on the integration entry to see the polling group, status, and last successful read for every enabled block.

## Updates

Updates are delivered through HACS. After a new release is published, HACS will show the available update in Home Assistant.

The repository uses GitHub Releases and the integration version from `custom_components/solar_inverter_modbus_tcp/manifest.json`.

## Development

Every integration change should increment the version according to the project's versioning policy and include an entry in `CHANGELOG.md`.

## License

MIT License.


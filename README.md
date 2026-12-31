# Solar Inverter Modbus TCP

A Home Assistant integration for monitoring and controlling a solar inverter over local Modbus TCP. Tested on real inverter hardware.

[![Open HACS Repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=karol3501&repository=solar_inverter_modbus_tcp&category=integration)
[![Latest Release](https://img.shields.io/github/v/release/karol3501/solar_inverter_modbus_tcp?style=flat&label=release)](https://github.com/karol3501/solar_inverter_modbus_tcp/releases)
[![HACS Validation](https://github.com/karol3501/solar_inverter_modbus_tcp/actions/workflows/hacs.yml/badge.svg)](https://github.com/karol3501/solar_inverter_modbus_tcp/actions/workflows/hacs.yml)
[![License](https://img.shields.io/github/license/karol3501/solar_inverter_modbus_tcp?style=flat)](https://github.com/karol3501/solar_inverter_modbus_tcp/blob/main/LICENSE)

## Installation

1. [Open the repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=karol3501&repository=solar_inverter_modbus_tcp&category=integration).
2. Download the integration and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and select **Solar Inverter Modbus TCP**.
4. Enter the connection details and complete the setup.

## Features

- **Solar production** — monitor voltage, current and power for individual PV inputs, plus total power and daily and lifetime production.
- **Grid monitoring** — track per-phase voltage and power, grid frequency, and daily and lifetime import and export energy.
- **Battery monitoring** — see state of charge, voltage, current, power, temperature, and charge and discharge energy.
- **Inverter controls** — set the export power limit, battery charge and discharge limits, and minimum and maximum state of charge.
- **Energy management** — select the EMS mode and configure Time of Use charging and discharging settings.
- **Optional equipment** — monitor generator output and monitor or control a compatible EV charger.
- **Energy Dashboard** — track solar production, grid import and export, and battery charge and discharge in Home Assistant.

## Configuration

Enter the connection details when adding the integration.

| Field | Description | Default |
| --- | --- | --- |
| Host | IP address or hostname of the Modbus TCP endpoint | Required |
| Port | Modbus TCP port | `502` |
| Unit ID | Modbus address of the inverter | `1` |

Use **Configure** to adjust the integration options.

| Field | Description | Default |
| --- | --- | --- |
| Scan interval | Target interval for live readings | `10 s` |
| Inverter rated power | Nominal power of the inverter | `10,000 W` |
| Export power limit | Maximum export power available in the Home Assistant control | `1,000 W` |
| Enable generator | Show generator measurements | Off |
| Enable EV charger | Enable detection and controls for a compatible EV charger | Off |
| EV charger rated power | Rated power used to set the EV charging control limits | `11 kW` |

Use **Reconfigure** to change the host, port or unit ID after setup.

# ensto-hacs

Home Assistant custom integration for Ensto Bluetooth thermostats
(ECO16-BT, ELTE6-BT and other Ensto thermostats using the same BLE interface),
installable via [HACS](https://hacs.xyz).

## Features

- Bluetooth Low Energy connection to supported Ensto thermostats
- Sensors: room temperature, floor temperature, target temperature, signal
  strength, energy today
- Binary sensors: relay state, boost, calendar, vacation
- Services: `set_boost`, `set_vacation`, `get_information`
- Diagnostics and system health support

## Installation

### HACS (recommended)

1. Add this repository to HACS as a custom repository:
   `https://github.com/juuso123/ensto-hacs` (category: **Integration**).
2. Install **Ensto** from HACS.
3. Restart Home Assistant.

### Manual

1. Copy the `custom_components/ensto` folder into the `custom_components`
   folder of your Home Assistant configuration directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & Services**.
2. Click **Add Integration** and select **Ensto**.
3. Pick your thermostat from the discovered devices and enter its reset code.

A Bluetooth adapter (or Bluetooth proxy within range) is required. The
integration declares a dependency on the `bluetooth` integration and uses
`bleak` with `bleak-retry-connector`.

## Development

- Validation: `.github/workflows/validate.yml` runs `hassfest` and the
  [HACS action](https://github.com/hacs/action) on every push and pull request.
- Code style: [ruff](https://github.com/astral-sh/ruff) (`ruff check .`).

## License

[GPL-2.0](LICENSE)

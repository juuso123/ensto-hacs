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

This repository is a custom integration, so it is not available in the
default HACS store.

1. Make sure [HACS](https://hacs.xyz/docs/use/download/) is installed.
2. Open **HACS** in the Home Assistant sidebar.
3. Select the **three-dot menu** in the top-right corner and choose
   **Custom repositories**.
4. Paste `https://github.com/juuso123/ensto-hacs` into **Repository**, set
   **Type** to **Integration**, and select **Add**.
5. Select **Download** on the **Ensto** card and pick the latest version.
6. Restart Home Assistant: **Settings → System → Restart**.

Updates are installed the same way: HACS shows an **Update** action when a
new release is available, followed by a restart.

### Manual

1. Download the latest release and copy the contents of
   `custom_components/ensto/` into the `custom_components/ensto/` folder of
   your Home Assistant configuration directory, so the final layout is
   `<config>/custom_components/ensto/manifest.json`.
2. Restart Home Assistant: **Settings → System → Restart**.

Home Assistant installs the Python requirements (`bleak`,
`bleak-retry-connector`, and friends) automatically on startup.

## Configuration

1. Make sure a Bluetooth adapter is working on the host (or an ESPHome
   [Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) is
   within range of the thermostat).
2. Go to **Settings → Devices & services**. Once a thermostat is in range,
   Home Assistant shows a discovered **Ensto** card — select **Configure**
   (or use **Add Integration** → **Ensto**).
3. Pick your thermostat from the discovered devices and enter its reset code.

The integration declares a dependency on the `bluetooth` integration and
uses `bleak` with `bleak-retry-connector`.

## Development

- Validation: `.github/workflows/validate.yml` runs `hassfest` and the
  [HACS action](https://github.com/hacs/action) on every push and pull request.
- Code style: [ruff](https://github.com/astral-sh/ruff) (`ruff check .`).

## License

[GPL-2.0](LICENSE)

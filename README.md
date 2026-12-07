# ensto-hacs

Home Assistant custom integration for Ensto Bluetooth thermostats
(ECO16-BT, ELTE6-BT and other Ensto thermostats using the same BLE interface),
installable via the built-in Home Assistant Marketplace.

## Features

- Bluetooth Low Energy connection to supported Ensto thermostats
- Climate entity for each thermostat:
  - Current temperature follows the thermostat's active heating mode —
    the floor sensor in floor mode, the room sensor otherwise
  - Boost and vacation functions exposed as presets
  - Heating/idle action from the thermostat relay state
  - Read-only target temperature with limits from the thermostat
  - Optional external temperature and humidity sensors can replace the
    thermostat's own room reading
- Read-only heating mode sensor (floor, room, combination, power, force)
  following the thermostat's own setting
- Sensors: room temperature, floor temperature, target temperature, target
  percentage, potentiometer percentage (actual output level, only available
  when the heating mode is power or force), active mode, boost remaining
  time (while boost is active), heating power, signal strength, energy
  today
- Optional overrides for the device's heating power, floor area and floor
  sensor type in the integration options — the heating power override is
  used when calculating energy usage
- Config entities that write settings to the thermostat: floor temperature
  limits, room sensor calibration, power control cycle, child lock,
  adaptive control, force output percentage, energy price and currency,
  heating power, floor area, floor sensor type, LED brightness and
  day-light saving
- Binary sensors: relay state, boost, calendar, vacation, alarm
  (floor/room sensor faults and other thermostat alarms)
- Services: `set_boost`, `set_vacation`, `get_information`
- Automatic thermostat clock sync: the device clock must be set on first
  connection and drifts over time, so the integration writes the current
  Home Assistant time whenever the thermostat clock is off by more than a
  minute (at most once per hour)
- Diagnostics and system health support

## Compatible thermostats

The integration works with Ensto Bluetooth floor heating thermostats that
use the same BLE interface. The following models are currently detected
during discovery:

- **Ensto ECO16BT-E** (advertises as `ECO16-BT`) — shown below
- **Ensto ELTE6-BT**

<img src="images/eco16bt-e.jpg" width="160" alt="Ensto ECO16BT-E floor heating thermostat">

Other Ensto thermostats using the same Bluetooth interface may also work,
but only the models above are recognized by the discovery flow.

## Installation

### Marketplace (Home Assistant 2026.11 or newer, recommended)

Since Home Assistant 2026.11, the former HACS store is built into Home
Assistant as the **Marketplace**. There is nothing to install; a separate
HACS installation is no longer possible or needed on 2026.11 or newer.

1. Go to **Settings → Marketplace**. The first time, read the community
   content notice and select **I understand the risks and agree**.
2. Select **Add from link** and enter
   `https://github.com/juuso123/ensto-hacs`.
   Adding a custom repository requires a one-time GitHub device sign-in.
3. Open the **Ensto** card and select **Install**.
4. You land straight in the setup flow — no restart needed for a new
   install.

Updates appear under **Settings → Updates** like other Home Assistant
updates. Unlike new installs, updates require a restart afterwards; Home
Assistant shows a repair letting you restart.

### HACS (Home Assistant 2026.10 or older)

On older Home Assistant versions, install via
[HACS](https://hacs.xyz): add this repository as a custom repository
(category **Integration**), select **Download**, and restart Home
Assistant.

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
2. Put the thermostat into pairing mode: press the **BLE reset button** for
   more than 0.5 seconds — the blue LED starts to blink in 0.5 second
   periods. The thermostat only advertises itself to Home Assistant while
   pairing mode is active.
3. Go to **Settings → Devices & services**. Home Assistant shows a
   discovered **Ensto** card — select **Configure** (or use **Add
   Integration** → **Ensto**).
4. Pick your thermostat from the discovered devices and enter its reset code.

The integration declares a dependency on the `bluetooth` integration and
uses `bleak` with `bleak-retry-connector`.

## Climate entity

Each thermostat gets a climate entity named after the device (for example
`climate.kitchen`). The thermostat's own functions are used wherever
possible:

- **Presets** map to the thermostat's boost and vacation functions:
  **Boost** activates boost with the default offset and duration,
  **Vacation** activates the vacation period stored on the thermostat,
  and **None** turns both off.
- **Current temperature** follows the thermostat's active heating mode:
  the floor sensor temperature in floor mode, the room sensor temperature
  otherwise. The heating/idle state is read from the thermostat relay.
- **Target temperature is read-only**: the thermostat does not allow the
  target to be set remotely, so it can only be changed on the thermostat
  itself. The reported target, together with the minimum and maximum limits
  stored on the thermostat, is exposed as entity attributes.
- Extra attributes expose the thermostat's own settings: target, floor
  temperature, active mode (`manual`, `calendar` or `vacation`), boost
  remaining time/setpoint/offset, vacation period, and calendar state.

### Heating mode

The heating mode is set on the thermostat itself, so Home Assistant only
reports it. Each thermostat gets a read-only **Heating mode** sensor (for
example `sensor.kitchen_heating_mode`) showing the thermostat's own
setting:

- `floor` — regulates by the floor sensor
- `room` — regulates by the room sensor
- `combination` — regulates by both sensors
- `power` — regulates by output percentage
- `force` — forces the output to a fixed percentage

The sensor follows the thermostat; change the mode on the device and the
sensor updates on the next poll. Use the `ensto.get_information` service
to read back the active heating mode and other device details. The
response also includes a `settings` section with the day-light saving
configuration, power control cycle, child lock register, LED brightness,
energy unit/price, active alarm codes and master/slave state, plus the
full boost configuration.

## External temperature and humidity sensors

If the thermostat is placed where its built-in reading is not ideal (for
example behind a cabinet), you can use external sensor entities instead:

1. Select the thermostat and choose **Configure**.
2. Pick an external room temperature sensor and optionally an external
   humidity sensor. Any `sensor` entity can be chosen — device class is
   not required.
3. Save — the integration reloads and the climate entity now reports the
   external readings.

While the external sensor is unavailable, the climate entity automatically
falls back to the thermostat's own reading. Temperature sensors reporting
in °F are converted to °C. Note that the external sensor changes only what
Home Assistant displays; the thermostat itself always controls by its own
sensors.

## Device settings options

The integration normally reads the device's own settings for heating
power, floor area and floor sensor type. To override them (for example
when the thermostat is not paired with the manufacturer app), select the
thermostat and choose **Configure**:

- **Heating power (W)** — the rated heating power used when converting
  the thermostat's duty-cycle data into energy values. Leave empty to use
  the value stored on the thermostat.
- **Floor area (m²)** — the heated floor area shown in the floor area
  sensor. Leave empty to use the device value.
- **Floor sensor type** — the floor sensor model (for example `47kOhm`),
  shown in the floor sensor type sensor. Leave empty to use the device
  value.

Empty fields always mean "use the value read from the thermostat".

## Config entities

Device-stored settings are exposed as **configuration entities** that
write directly to the thermostat (all values are also read back from the
device on every poll):

- **Floor limit minimum / maximum** (°C) — the target temperature limits
  used in combination mode. Both limits are written together; the spec
  requires the maximum to be at least 8 °C above the minimum and both to
  stay within 5–50 °C.
- **Room sensor calibration** (°C, −5…+5) — the calibration offset for the
  room temperature sensor.
- **Power control cycle** (min, 30–180) — the power control cycle time.
- **Child lock** (switch) — the application child lock register (not a
  security feature per the spec).
- **Adaptive control** (switch) — adaptive temperature control on/off.
- **Force output percentage** (%) — the force control potentiometer
  setpoint. Per the spec this is the only external control path for the
  output percentage; writing it brings the thermostat into force mode.
  The number is only available when the device reports a target
  percentage (power or force mode).
- **Energy price** — the energy unit price stored on the thermostat (used
  by the manufacturer app; the currency code already stored on the device
  is preserved).
- **Energy currency** — the currency code stored on the thermostat
  (EUR/SEK/NOK/RUB/USD); the stored price is preserved.
- **Heating power** (W, 0–9999) and **Floor area** (m²) — the application
  memory slots written to the device. Note that overrides set in the
  integration options still take precedence for the reported sensors and
  energy calculations.
- **Floor sensor type** — the floor sensor model (6,8kOhm…47kOhm). Only
  the type byte is replaced; the sensor parameters stored on the device
  are written back unchanged.
- **LED red / green / blue** (0–100) — the LED brightness channels;
  writing one channel preserves the others.
- **Day-light saving** (switch) — enables or disables the automatic
  summer/winter time change, keeping the stored timezone offsets.

These entities are hidden by default under the device's **Configuration**
section.

## Development

- Validation: `.github/workflows/validate.yml` runs `hassfest` and the
  [HACS action](https://github.com/hacs/action) on every push and pull request.
- Code style: [ruff](https://github.com/astral-sh/ruff) (`ruff check .`).

## License

[GPL-2.0](LICENSE)

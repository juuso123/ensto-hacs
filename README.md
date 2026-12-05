# ensto-hacs

Home Assistant HACS custom component for Ensto devices.

> [!WARNING]
> This integration is under active development. Device communication is not
> implemented yet; the repository currently contains the basic integration
> scaffold.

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
3. Follow the configuration flow.

## Development

- Validation: `.github/workflows/validate.yml` runs `hassfest` and the
  [HACS action](https://github.com/hacs/action) on every push and pull request.
- Code style: [ruff](https://github.com/astral-sh/ruff) (`ruff check .`).

## License

[MIT](LICENSE)

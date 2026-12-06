# Changelog

All notable changes to this project are documented in this file.

## [v0.4.0] - 2026-12-06

- Generate changelog on release (03da271)
- Keep manifest formatting when bumping version (e1b23e2)
- Add release workflow that bumps manifest version and creates a GitHub release (5e8a013)
- Trigger CI to verify pip cache restore (083b57d)
- Cache pip requirements in Tests workflow (e406643)
- Upgrade GitHub Actions to Node 24 versions (b25b999)
- Mock bluetooth mgmt socket so bluetooth setup works on CI runners (9cc1ebd)
- Use latest pytest-homeassistant-custom-component on Python 3.13 (da402b1)
- Add pyserial to test requirements (500ac3f)
- Pin test dependencies to Python 3.12-compatible HA version (8516429)
- Add full integration test suite and fix setup/unload/service bugs (0ab6f10)
- Add config flow tests and fix discovery bugs (d28060f)
- Add Ensto brand images (c4f9ccf)
- Add integration categories to manifest (8c44208)
- Sort manifest keys for hassfest (542639c)
- Switch license to GPL-2.0 (44f8dbd)
- Fix hassfest manifest errors and add config schema (a50f8f6)
- Fix lint issues and missing datetime import (6825f14)
- Replace scaffold with Ensto BT integration implementation (39f0cd3)
- Add basic Home Assistant custom component scaffold for Ensto (228b259)
- Initial commit (32b5355)

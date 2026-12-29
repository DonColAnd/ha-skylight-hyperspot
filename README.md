# Skylight Hyperspot Home Assistant Integration

Custom Home Assistant integration for Skylight Hyperspot aquarium lights.

![Skylight Hyperspot icon](custom_components/skylight_hyperspot/brand/icon.png)

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=DonColAnd&repository=ha-skylight-hyperspot&category=integration)

## Features

- Local control
- Brightness control
- Color temperature / warm-white / cold-white mixing
- Auto mode button with live AQCT-3 state synchronization
- No cloud required

## Notes

Hardware testing so far has been limited to:

- Skylight Hyperspot M AQCT-3

The internal channel scaling values may differ between Skylight models.

For the Hyperspot M AQCT-3 model:
- 0–10000 was used as the warm/cold channel range.

Other models may use:
- lower maximum values
- higher maximum values
- different scaling behavior

## Auto Mode

The current auto/schedule resume button is still experimental.

Known behavior:
- Works on the tested AQCT-3 model
- May not instantly apply the current schedule state
- Behavior may differ between firmware versions and Skylight models

The lamp retains and executes its own saved schedule. On the tested AQCT-3, Home Assistant reads the resulting output immediately after resuming the schedule and then every 60 seconds. It never rewrites the saved schedule.

## Installation

### Home Assistant Marketplace / HACS

1. Open **Marketplace** (HACS) in Home Assistant and search for **Skylight Hyperspot**.
2. Select the integration, download it, and restart Home Assistant.

If the integration is not listed yet, add the custom repository as a fallback:

1. Open HACS, then the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/DonColAnd/ha-skylight-hyperspot` with category **Integration**.
3. Search for Skylight Hyperspot, download it, and restart Home Assistant.

### Setup

1. Make sure Home Assistant can reach the lamp on your local network.
2. Go to **Settings → Devices & services → Add integration**.
3. Search for **Skylight Hyperspot**.
4. Enter the lamp's local IP address (or hostname) and choose a name. The integration checks the firmware response before adding the device; an address that cannot be reached is rejected. The same configured address cannot be added twice.
5. The device exposes two entities:
   - **Light**: on/off, brightness and warm/cold color temperature (2700–6500 K).
   - **Auto / Schedule** button: resumes the lamp's built-in schedule (experimental).

### State and connection recovery

For the tested AQCT-3 (firmware `1.6.5.U.0`), the local `ctrl=g7` readback reports the operating mode and both actual PWM outputs, including during the lamp's native schedule. The integration uses these values to update on/off and brightness immediately after commands and every 60 seconds. Color temperature is an approximate reconstruction from the warm/cold channel mix, not a sensor measurement. Brightness is the brighter channel's normalized intensity, matching the integration's existing command convention.

The native schedule remains on the lamp. Resuming it outside the lighting window reports **off** instead of keeping the last manual brightness; the sunrise/sunset follows via polling. A missing or unrecognized readback never claims a specific scheduled brightness. Other models/firmwares fall back to **assumed state** and firmware reachability polling; when switching to Auto, state becomes unknown until a valid readback or a new manual command. The last manual brightness and color preference is restored independently after a restart. No startup or polling command changes the lighting.

The status response contains device/network metadata. Only mode and two validated numeric channel values are interpreted; no raw response, credentials, or network metadata is logged or stored. Unknown formats are rejected conservatively.

Both entities periodically check reachability (every 60 seconds); the button uses the read-only firmware query. If the connection drops they become unavailable; after a successful check they recover automatically without restarting Home Assistant. Failed commands report a service-call error rather than silently succeeding. No automatic replay of a failed command is attempted.

## Disclaimer

This project is not affiliated with Skylight.

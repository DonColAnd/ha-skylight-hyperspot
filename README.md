# Skylight Hyperspot Home Assistant Integration

Custom Home Assistant integration for Skylight Hyperspot aquarium lights.

![Skylight Hyperspot icon](custom_components/skylight_hyperspot/brand/icon.png)

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=DonColAnd&repository=ha-skylight-hyperspot&category=integration)

## Features

- Local control
- Brightness control
- Color temperature / warm-white / cold-white mixing
- Auto mode button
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

The exact native app auto/schedule mechanism is still being reverse engineered.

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

The available local API does not expose a reliable readback of light power, brightness or color temperature. Home Assistant therefore displays an **assumed state**, restoring its last known settings after a restart without transmitting a command to the lamp. The initial state is unknown until a successful command or previously saved state is available. Changes made in the native app or by the lamp's own schedule may not be reflected by the light entity.

Both entities periodically check the lamp using a read-only firmware query (every 60 seconds). If the connection drops they become unavailable; after a successful check they recover automatically without restarting Home Assistant. Failed commands report a service-call error rather than silently succeeding. No automatic replay of a failed command is attempted.

## Disclaimer

This project is not affiliated with Skylight.

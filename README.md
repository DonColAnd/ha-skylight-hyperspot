# Skylight Hyperspot Home Assistant Integration

Custom Home Assistant integration for Skylight Hyperspot aquarium lights.

![Skylight Hyperspot icon](custom_components/skylight_hyperspot/brand/icon.png)

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=DonColAnd&repository=ha-skylight-hyperspot&category=integration)

## Features

- Local control
- Brightness control
- Color temperature / warm-white / cold-white mixing
- Auto mode button with live AQCT-3 state synchronization
- Experimental native daily schedule editor and live day playback (AQCT-3, verified firmware 1.6.5.U.0)
- Compact dashboard card with expandable schedule overview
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

The lamp retains and executes its own saved schedule. On the tested AQCT-3, Home Assistant reads the resulting output immediately after resuming the schedule, with a bounded series of read-only follow-up checks while the controller settles, then every 60 seconds. Resuming Auto never rewrites the saved schedule. Only an explicit save in the new editor can change the stored plan.

## Installation

The minimum supported Home Assistant version for v0.3.5 is 2026.10.4 (tested baseline).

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

### Native schedule editor (experimental)

Open **Skylight** in the Home Assistant sidebar (administrator only). It is registered by the integration automatically after restarting HA; refresh your browser if it still has the old frontend. Alternatively, add the **Skylight Schedule Editor** card to an existing dashboard using the card picker, or use this YAML:

```yaml
type: custom:skylight-schedule-card
```

1. Select the configured lamp. The editor imports the actual native daily programme, including time, intensity and colour mix. Opening and refreshing the editor are read-only. Selecting or dragging a point changes only the draft unless Live preview has been explicitly enabled.
2. Edit the daily curve by dragging its points, or select a point and use its time field and sliders. Add or remove points (2–10, at least one minute apart). Intensity ranges from 0 to 100%; native colour mix ranges from 0 (cool only), through 100 (both channels), to 200 (warm only). The coloured curve previews the mix, brightness and midnight transition. The lamp's actual output depends on its calibration.
3. Resume **Auto / Schedule** with the editor button or the existing HA entity if the lamp is in manual mode. Click **Review & save**, then **Apply to lamp**. This explicit action sends the native schedule. The lamp continues independently if HA is offline.
4. **Load backup as draft** brings back the previous stored programme. Review and apply it if desired; opening the backup never changes the device.

The editor currently enables saving only on the AQCT-3 running firmware `1.6.5.U.0`, the hardware/firmware combination verified with a native round trip. Other firmware/model combinations remain on the existing light and Auto button. The native schedule editor is experimental even in this release; an identical native schedule replay was verified on physical hardware and edited curves were tested using a simulated lamp and the real HA API. New time/colour combinations have not yet been exhaustively verified on hardware.

Safety: a fresh read of both native schedule endpoints and revision check prevent overwriting stale data; a per-lamp, readback-verified backup is persisted in HA before transmitting. The upload is serialized with manual light commands, uses native boundary/crossover samples, requires both controller CRCs to match before committing, and verifies all points and automatic mode after saving. A failed transfer attempts one verified restoration of the previous schedule; if the controller cannot be reached or restoration is uncertain, it reports failure and retains the backup. Do not edit the lamp simultaneously in SL Control. Loading a dashboard, startup, polling or switching views never sends a schedule. Saving may briefly start the updated light curve. No external service receives the plan.

### State and connection recovery

For the tested AQCT-3 (firmware `1.6.5.U.0`), the local `ctrl=g7` readback reports the operating mode and both actual PWM outputs, including during the lamp's native schedule. The integration uses these values to update on/off and brightness immediately after commands and every 60 seconds. Returning to Auto also triggers five short follow-up reads over roughly 16 seconds, so temporarily stale manual output does not remain on the dashboard for a minute. New manual commands or preview updates cancel the burst. Color temperature is an approximate reconstruction from the warm/cold channel mix, not a sensor measurement. Brightness is the brighter channel's normalized intensity, matching the integration's existing command convention.

The native schedule remains on the lamp. Resuming it outside the lighting window reports **off** instead of keeping the last manual brightness; the sunrise/sunset follows via polling. A missing or unrecognized readback never claims a specific scheduled brightness. Other models/firmwares fall back to **assumed state** and firmware reachability polling; when switching to Auto, state becomes unknown until a valid readback or a new manual command. The last manual brightness and color preference is restored independently after a restart. Normal startup and polling do not change the lighting. An interrupted, explicitly activated Live preview has a recovery marker and attempts to resume the stored automatic programme on restart.

The status response contains device/network metadata. Only mode and two validated numeric channel values are interpreted; no raw response, credentials, or network metadata is logged or stored. Unknown formats are rejected conservatively.

Both entities periodically check reachability (every 60 seconds); the button uses the read-only firmware query. If the connection drops they become unavailable; after a successful check they recover automatically without restarting Home Assistant. Failed commands report a service-call error rather than silently succeeding. No automatic replay of a failed command is attempted.

### Live preview (experimental)

The optional **Live preview** toggle temporarily applies the selected
schedule point's brightness and cool/warm mix to the actual lamp while
you drag points or adjust sliders. It never saves the draft. Stop Live
preview to return to the stored automatic programme, then use Review &
save if desired. Changes are coalesced and rate-limited; if the browser
disconnects, the integration attempts to resume Auto after 20 seconds
and retries if unreachable. Sessions expire after fifteen minutes. A local recovery marker also enables
restoration after Home Assistant restarts. A physical lamp that cannot
be reached cannot be restored until connectivity returns. Other HA
manual light commands are paused during live preview.

For the unofficial, verified AQCT-3 protocol description, see
[SKYLIGHT-AQCT3-API.txt](docs/SKYLIGHT-AQCT3-API.txt).

### Accelerated day playback (experimental)

Use the timeline slider to inspect any time of day, or press Play for a
30-second, 1, 2, 3, 5 or 10-minute full-day preview. The playhead follows the daily
brightness and native cool/warm colour curve, including the overnight
transition. Playback is graphical by default. With Live preview enabled,
the physical lamp follows the interpolated values; stopping or reaching
the end resumes Auto without modifying the stored schedule. Pause holds
the currently previewed time (subject to the live-preview lease). Stop
returns to point editing; the draft remains intact.

The lower time, brightness and colour controls become read-only
playback indicators and follow the current playhead. Stopping restores
the previously selected point and its original draft values.

The dashed playhead and its marker can also be dragged directly on the
chart, or clicked elsewhere on the chart during playback to seek.

### Compact dashboard card

In the Lovelace card picker, choose **Skylight Hyperspot**. The first
configured lamp is discovered automatically; use the visual card editor to
choose a different lamp or expand the schedule by default. The compact card
shows normal on/off, current brightness and a colour-temperature slider;
tap the lamp name for Home Assistant's usual more-info controls.
Expand **Daily schedule** for the native daily curve, current-time marker,
upcoming point, Auto button and link to the full editor. The schedule is
read-only in this card and loads only when expanded. It does not create
helpers or automations. Admin access is necessary to read the native plan.
Optional YAML:

```yaml
type: custom:skylight-hyperspot-card
name: Aquarium
expanded: false
```

## Disclaimer

This unofficial community integration is not affiliated with Skylight.

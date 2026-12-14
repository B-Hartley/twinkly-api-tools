# First audible Symphony rehearsal

This limited release supports silent lighting or the released four-minute
narrated mix. Twinkly brightness is limited to 1–10%. Optional house choreography
is available only with an explicit `house_brightness_pct` from 1–25%; it defaults
off. Car participation and full-power Symphony remain disabled. The first
example below uses Twinkly only.

The [saved-season preview](../docs/SYMPHONY_STATUS.md#rehearse-a-saved-revision)
can use the bundled 1.0.0 MP3 without a Sonos installation. The following
instructions are for physical rehearsals. If the active season has locked
settings, match them exactly. For example, 10% speaker volume in the card
is `volume: 0.1` in the action. Changing the house selection or levels on
a locked season requires a new reviewed draft.

1. Install the integration from the release containing this change and restart Home Assistant.
2. Copy [christmas_symphony.mp3](../assets/symphony/christmas_symphony.mp3) to the existing soundtrack directory under Home Assistant's `www` directory. Do not re-encode or rename the file. The server verifies the local file's release checksum and size before preparing the show.
3. Use the same Home Assistant HTTP(S) `/local/` base URL as your installed legacy soundtracks (Sonos must be able to reach it). For example, if the MP3 is at `/config/www/shows/christmas_symphony.mp3`, the base URL ends in `/local/shows`.
4. Register the [bundled dashboard module](BUNDLED_DASHBOARD_INSTALL.md), review and activate a season profile, and check the Symphony Readiness Card.
5. Ensure Sonos Move is idle or paused, unmuted and ungrouped. Start with modest volume and brightness. In Developer Tools → Actions:

```yaml
action: twinkly_area_state.prepare_christmas_show
data:
  variant: symphony
  audio: true
  audio_base: https://YOUR_HA_HOST/local/shows
  volume: 0.1
  brightness_pct: 5
  symphony_house: false
  symphony_car: false
```

Replace the example base URL with your existing working audio base. Wait for Ready, then use the existing GO control or `twinkly_area_state.start_prepared_show`. Use `twinkly_area_state.stop_christmas_show` to stop. Verify speech, synchronization, countdown, finale, and cleanup physically. The local checksum does not establish that the speaker can reach the URL; existing Sonos preparation and playback checks remain required.

The programme helper may need a Symphony entry before its prepare menu supports this variant; the direct integration action above does not depend on that helper.

For a separate, intentional house rehearsal, select Include house lights in the
readiness check, then set `symphony_house: true` and `house_brightness_pct: 10`
in the Prepare data. Keep `symphony_car: false`. Undimmable lamps are excluded
below 100%; review the resolved rooms and warnings before using GO.

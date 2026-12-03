# First audible Symphony rehearsal

This limited release supports Twinkly-only rehearsals with either silent lighting or the released four-minute narrated mix. House lighting and car participation remain disabled. Brightness is limited to 1–10%.

1. Install the integration from the release containing this change and restart Home Assistant.
2. Copy [christmas_symphony.mp3](../assets/symphony/christmas_symphony.mp3) to the existing soundtrack directory under Home Assistant's `www` directory. Do not re-encode or rename the file. The server verifies the local file's release checksum and size before preparing the show.
3. Use the same Home Assistant HTTP(S) `/local/` base URL as your installed legacy soundtracks (Sonos must be able to reach it). For example, if the MP3 is at `/config/www/shows/christmas_symphony.mp3`, the base URL ends in `/local/shows`.
4. Install the updated Symphony Readiness Card, review and activate a season profile, and check readiness.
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

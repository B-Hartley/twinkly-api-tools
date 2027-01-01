# Landing window countdown • 31 December 2026 → 1 January 2027

The landing window counted down in gold from 30 to 1. At midnight it switched to Music spectrum while the Sonos Move played *Auld Lang Syne* by The Royal Scots Dragoon Guards. The operator saw the countdown and equaliser from indoors, heard the music and stopped it manually about 31 seconds in. The short live play time was intentional. The full track completed in rehearsal.

**Start with a fresh map for the next installation.** The timings and audio setup are reusable. The 2026 geometry depends on the physical placement of the LEDs.

## What to keep

These are Home Assistant UI editor exports with installation-specific automation IDs omitted. They are reference files only. The two automations still have their original date guards. The script runs on demand and controls real equipment.

| Editor | File | Purpose |
| --- | --- | --- |
| Automation | [Dark warm-up](dark-warm-up.yaml) | Start the controller in black at 23:58:45 and retry once if the light remains off. |
| Automation | [Countdown and music](countdown-and-music.yaml) | Start at 23:59:30, change the lights on the clock, start the audio stream ahead of midnight and clean up. |
| Script | [1% rehearsal](rehearsal.yaml) | Warm up first, count down for 30 seconds from readiness, then request playback at 1% volume. |

The live automation runs independently of the rehearsal. All times below are local to Home Assistant (Europe/London). The implementation used [Twinkly Area Manager v0.4.8](https://github.com/B-Hartley/twinkly-api-tools/releases/tag/v0.4.8) and Music Assistant 2.11.3. [PR #195](https://github.com/B-Hartley/twinkly-api-tools/pull/195) added the 30 effects. The separate spoken five-digit test programme was unchanged.

## Rebuild for the next season

1. **Map the actual display.** Identify controllers, check Front group membership, photograph the panes and recapture the landing window in 2D. Check the LED count, coordinate orientation, spacing, pane boundaries, wiring order and RGB or RGBW format. Keep private controller archives outside the public repo.
2. **Check the renderer before enabling the show.** The [digit renderer](../../../custom_components/twinkly_area_state/countdown.py) expects 210 LEDs and a two-dimensional map. It splits the normalised width at the midpoint, renders one seven-segment digit per half for 30–10, then uses the full width for 9–1. Update the geometry and validation for changed hardware. Check 30, 28, 11, 10, 9, 8, 2 and 1 from the street for legibility and mirroring. Verify all 30 distinct effects and Music spectrum appear on the new light. Run the [wire-order tests](../../../tests/test_landing_digits.py) and [countdown tests](../../../tests/test_landing_countdown.py).
3. **Connect the visualiser.** Follow the [Music Assistant sync guide](../../MUSIC_SYNC.md). Group the **WLED Sync (port 11988)** light under **Sonos Move** in Music Assistant. Leave other speakers out. The native Sonos group can still show the Move alone. The track source selector controls colour changes. It cannot create the audio feed. Check the Move appears in the selector after startup. A Twinkly integration reload after the players had loaded restored a missing option during preparation.
4. **Rehearse with the Move idle.** Check the two media player entities, the autoplay switch and the track URI against the current installation. Use the Music Assistant entity for playback and the native Sonos entity for the track source and snapshot. Disable autoplay manually for the archived rehearsal and restore it afterwards. The live automation handles autoplay itself. Both versions replace the Music Assistant queue. Use an empty queue. The 1% limit is speaker volume, while the light runs at 75%.
5. **Measure the audio delay again.** The manual rehearsal sends play at zero. Compare that request with the AirPlay bridge start and the first audible sound. The live version advanced the request by 5.5 seconds based on a roughly 5.6-second rehearsal delay. Run a separate low-volume, clock-timed test of the adjusted lead. Verify the track ID in the playback conditions, duration limits and cleanup if changing the song.
6. **Install only for the intended night.** Paste each automation separately into the Home Assistant automation YAML editor. Update both date conditions, aliases and descriptions. For the next New Year the trigger date is **2027-12-31**, even though the celebration is for 2028. Update entity IDs inside templates as well as targets. Check the normal Front schedule and other automations for conflicts. The 2026 Front display normally switched off at 22:00. The live show turns Landing off at the end. It does not resume a previous Front movie.
7. **Check again around 23:45.** Verify both triggers, availability, mute state, the light effects and the WLED group in Music Assistant. Leave the Move idle and avoid restarts. The readiness check was separate from the two Home Assistant automations. Retire the one-off entries after saving the next run's results.

## Timing and recovery

The midnight target is computed once as 23:59:30 plus 30 seconds. Each number waits for its own deadline, skipping expired slots instead of replaying late frames. Music and light commands run in parallel. Warming up in black prevented a slow controller from consuming the first part of the countdown.

| UK time | Live observation |
| --- | --- |
| 23:58:45.219–23:58:48.309 | Warm-up completed on the first attempt. |
| 23:59:30.356 | Main automation started. The retained repeat trace covers 20–1. |
| 23:59:54.508 | Music Assistant logged the play request. |
| 23:59:59.002 | Home Assistant sent Countdown 1. |
| 00:00:00.004 | Home Assistant sent Music spectrum. These command times do not measure physical LED latency. |
| 00:00:01.149 | AirPlay bridge scheduled the start. The log reported 1.138 seconds of dropped opening audio due to buffering. |
| 00:00:01.783 | The visualiser signal check had succeeded. No rainbow fallback was needed. |
| 00:00:31.554–00:00:32.914 | Manual stop detected. Volume, track source, music input and autoplay were restored, and lights switched off. |

The live automation saves the previous volume, sets 50% if the saved value is valid and restores it after playback. It disables autoplay so Music Assistant does not continue with similar tracks. The 236-second recording played through at 1% in the final rehearsal. No audio is bundled here.

If the spectrum stays dark, check the Music input switch's `music_signal` attribute during playback. A value of `waiting` during earlier rehearsals meant no packets had arrived. Adding the WLED light to the Music Assistant group resolved it. The live sequence waits up to 10 seconds for a signal after the playback check, uses Rainbow spiral if needed and allows another 25 seconds to return to Music spectrum. Check actual light and player states after any interrupted run, since Home Assistant can skip cleanup if a run is cancelled or the server restarts.

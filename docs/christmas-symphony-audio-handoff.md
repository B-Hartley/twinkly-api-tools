# Christmas Symphony: narrated audio handoff and rehearsal

Rehearse the complete four-minute narrated mix on the intended speaker to
check voice clarity, volume, countdown and finale timing. This audio rehearsal
can run independently of the orchestral lighting integration.

Full mapped-light playback is a separate release step. The development branch
currently contains a deliberate Symphony playback guard; producing the audio
does not make the lighting lifecycle ready for release.

## Release assets

Keep the original 240.000-second time origin when mastering and distributing
the narrated track. The orchestral notes, lighting events and narration cues
must remain aligned. Do not trim the opening or time-stretch the delivered mix.

The conductor uses the stock Daniel synthetic voice, directed as a warm,
articulate British conductor. The mixer writes these files:

| File | Purpose |
| --- | --- |
| `christmas_symphony.mp3` | Single narrated soundtrack for rehearsal and eventual show playback. |
| `christmas_symphony.wav` | Lossless 48 kHz stereo master of the same mix. |
| `christmas_symphony_voice.wav` | Aligned narration stem. |
| `christmas_symphony_music.wav` | Aligned music stem, lowered smoothly beneath the voice. |
| `christmas_symphony.srt` | Spoken text with estimated audible timing. |
| `christmas_symphony_mix_report.json` | Clip placement, processing, loudness measurements and audio checksums. |

The two PCM stems add exactly to the PCM master. Play the single mixed file
during rehearsal; keep the stems for editing. The musical score, narration
manifest and original instrumental recording remain separate source assets,
as does the 72-second instrument sampler.

`christmas_symphony.mp3` already matches the development plan's filename, so
**no rename is required**. A versioned installation copy is optional for
rollback or caching. If its filename changes, update the plan, helper's audio
map and stop ownership URL together when installing that release. Preserve
the release checksum and keep existing legacy-show audio under its own names.

## Reproduce the narrated mix

Install NumPy, SciPy and FFmpeg, then run from the repository root. This
example uses an existing instrumental master and a directory containing the
raw voice clips:

```bash
python tools/mix_symphony_narration.py \
  --music output/symphony/The_Great_Christmas_Symphony.wav \
  --manifest tools/symphony_narration.json \
  --clips output/symphony_voice/raw \
  --output output/symphony_narrated
```

Name each raw clip after its manifest cue ID, such as `welcome.wav` or
`countdown_5.mp3`; the accepted formats are WAV, MP3, FLAC and M4A, with WAV
taking precedence. The command mixes existing recordings; it does not
generate or request new speech. Use the actual clips directory in `--clips`.

The instrumental must decode to exactly 240 seconds. The mixer preserves its
time origin, fits complete spoken takes within their cue windows, lowers the
music by 9 dB beneath speech by default, and preserves the 106–112-second
blackout. Clips that cannot fit within the maximum 1.15× tempo adjustment fail
instead of losing words. Check the mix report and listen to the result;
threshold-based speech timestamps are approximate. `--duck-db` and
`--ceiling-dbfs` expose the mix controls, and `--no-mp3` skips MP3 encoding.

## What the current installation supports

A read-only inspection found an existing programme-control helper with
`prepare`, `audio_rehearsal` and `stop_audio` commands. Its audio rehearsal path
uses the configured speaker's current volume and calls only media playback.
It checks that a show is inactive, audio cleanup is not pending, and the
speaker is available, ungrouped and unmuted. Its stop path acts only when the
speaker's current URL matches one of its known Christmas soundtrack URLs.

That helper currently maps the legacy V1, V2 and V3 programmes and Countdown;
it does not map Symphony. The inspected programme selector advertises V1, V2
and V3. The installed prepare-show service also advertises only those three
legacy show variants. These are observations of the inspected installation,
not assumptions about every installation of this repository.

The read-only inspection did not start playback, prepare a show, operate a
light, change a helper or alter the speaker's volume.

## Put the finished audio where the speaker can fetch it

The current helper builds its media URL from a configured base folder and a
soundtrack filename. For that existing approach, copy the final MP3 to the
matching directory under Home Assistant's `www` folder. A generic example is:

| Item | Example |
| --- | --- |
| Installed file | `<config>/www/shows/christmas_symphony.mp3` |
| Speaker URL | `https://YOUR_HOME_ASSISTANT/local/shows/christmas_symphony.mp3` |
| Expected duration | `240.000` seconds |
| Expected identity | SHA-256 from the audio release manifest |

Home Assistant maps `www` files to `/local/` URLs. Those files are served
without Home Assistant authentication, so this folder is for the released
soundtrack rather than credentials, private configuration or household maps.
Sonos must be able to reach the resulting HTTP or HTTPS URL directly.
See [Home Assistant HTTP hosting](https://www.home-assistant.io/integrations/http/#hosting-files)
and [Sonos media playback](https://www.home-assistant.io/integrations/sonos/#playing-media).

An alternative is to add the audio to Home Assistant's media folder and use
its media-source ID through the media browser. That changes how the existing
base-folder helper resolves media, so the helper must accept and resolve a
media-source ID explicitly if that route is chosen. See
[Home Assistant media sources](https://www.home-assistant.io/integrations/media_source/).

The connected audit tools expose inspection and playback, but no general
binary upload, SFTP or filesystem-write capability. Producing the file in the
build workspace therefore does **not** install it on Home Assistant. Use an
authorized file-transfer or media-upload surface, or an established
speaker-accessible media host. A chat download link alone does not establish
that the speaker can fetch the file.

## Add an audio-only Symphony rehearsal

Once the release file is installed and its URL has been verified, extend the
programme helper's audio map and selector with a Symphony entry. Keep these
changes explicit:

1. Resolve Symphony to the exact installed filename, normally `christmas_symphony.mp3`.
2. Retain the existing inactive-show and audio-cleanup checks.
3. Retain the speaker availability, grouping and mute checks. Check that its
   current volume is audible; the existing rehearsal helper does not raise
   a zero volume automatically.
4. Add the Symphony URL to the rehearsal stop ownership check, so Stop stops
   this rehearsal while leaving unrelated replacement audio alone.
5. Reject Symphony's **prepare lights** route with an explanatory message
   until the orchestral lighting release is complete. Adding an audio option
   must not imply that its lighting variant is available.
6. Validate the draft helper's references before saving it, then read back the
   saved configuration and selector options.

The first rehearsal is audio only. Check the complete track at the intended
listening position: speech intelligibility over the orchestra, the six-second
silence at 1:46–1:52, countdown numbers at 3:05–3:09, the finale at 3:10, and
the final resolution by 4:00. Confirm that Stop recognises the owned Symphony
URL. Record the chosen speaker volume separately from the mix's loudness.

This audio path does not require the Symphony lighting gate to be removed.
It also does not verify network latency or music-to-light alignment on real
controllers; those belong to the later combined rehearsal.

## Required work before a combined lighting rehearsal

The current source establishes useful building blocks but is not a released
Prepare → Ready → Go path for Symphony:

| Source location | Present behaviour | Work required before release |
| --- | --- | --- |
| `show.py::_start` | Validates a Symphony plan, then raises the explicit live-playback-not-released error. | Complete and test the Symphony lifecycle before changing the release gate. |
| `show.py::_symphony_plan` | Resolves a reviewed local season and creates a 240-second plan; audio is marked `available: false`. | Bind a verified release asset and pin the exact score, season revision and geometry/transport footprint used by Prepare. |
| `orchestra_live.py::compile_live` | Translates cached geometry and virtual leaves to physical controller indices without controller I/O. | Do not treat local fingerprint agreement as proof that lights have not been rehung; refresh/review the installed geometry and detect changed mappings before Go. |
| `show_lights.py::play_orchestra` | Hands owned groups to the transport while holding their locks and cleans up in `finally`. | Exercise cancellation during handoff and rendering, ownership loss, token expiry, maintenance stop, direct Stop and repeated Stop; demonstrate no stranded real-time session or lock wait. |
| `show.py::run` | Has an orchestral transport branch, currently unreachable through the release guard. | Verify prepared audio ownership, clock correction, error cleanup and positive/negative calibration offsets. |
| `orchestra_transport.py` | Streams grouped controllers with a 15 fps clock and skips stale frames. | Measure the actual installation at its participating LED count; validate controller formats, frame pacing and bounded failure cleanup. Standalone controllers remain unsupported by this adapter. |

One concrete audio-end difference needs attention during lifecycle work:
legacy `run_timeline` waits until the later of the shifted light end and the
unshifted audio end. The orchestral branch returns when its shifted light
clock reaches the score duration. With a negative calibration offset, its
subsequent cleanup could stop the soundtrack before the final audio samples.
Preserve the full audio ending and cover that case in a regression test.

The Symphony plan currently has no house-light cues. Any house or guest-light
participation must be added and tested explicitly, with the same restoration
and ownership rules as the existing shows.

After these conditions are met, deploy the reviewed release, validate its
season assignments, prepare a deliberately dim first rehearsal, confirm Ready,
and use the normal Go/Stop controls. Pure-renderer tests and offline previews
are valuable evidence, but they do not substitute for that measured combined
rehearsal.

## Audit references

- [Design issue #80](https://github.com/B-Hartley/twinkly-api-tools/issues/80)
- [Development PR #81](https://github.com/B-Hartley/twinkly-api-tools/pull/81)
- [Show lifecycle](../custom_components/twinkly_area_state/show.py)
- [Lighting ownership handoff](../custom_components/twinkly_area_state/show_lights.py)
- [Season compilation](../custom_components/twinkly_area_state/orchestra_live.py)
- [Local season storage](../custom_components/twinkly_area_state/orchestra_seasons.py)
- [Orchestral transport](../custom_components/twinkly_area_state/orchestra_transport.py)

The audited show and handoff source blobs were
`0e9d55a4f12f63470f2092483b2e74caf94ecd5d` and
`fafb2a8e37c92cc129eb534ef958551626dd52f4`, respectively. Installation-specific
hosts, entity identifiers, private geometry and device addresses are omitted
from this document.

# Twinkly Area Manager actions

In **Developer Tools → Actions**, select an action by name. For automations, prefix the names below with `twinkly_area_state.`. For example, to compare saved maps against reachable controllers while the display is idle, run

```yaml
action: twinkly_area_state.verify_archives
```

All actions use the single Area Manager entry. They return no response data.
Check persistent notifications for capture, comparison and import reports, or
the relevant status sensor for ongoing playback and tests. If the entry is
retrying or unloaded, restore connectivity and wait for setup before calling
an action. Stop shows and live effects before controller captures. Turn off
maintenance mode before contacting controllers.

## Maps, snapshots and diagnostics

These actions read local controllers and write files or references only in
Home Assistant. They do not change device layouts, group membership or cloud
state. Private files can contain hardware identifiers and LED positions.
Snapshot names use 1–64 letters, numbers, hyphens or underscores and must
start with a letter or number.

| Action | Inputs and effect |
| --- | --- |
| `capture_layout_diagnostics` | No inputs. Save exact layout responses and status files to `/config/twinkly_area_diagnostics/`. [Inspect them before sharing](HOME_ASSISTANT.md#layout-response-diagnostics). |
| `capture_groups` | Save 2D geometry and movie metadata for complete groups. Optionally supply a group UUID as `group_uid`. Set `overwrite` to true only with a single UUID to replace a reference and retain a backup. Defaults to all groups and no replacement. |
| `replace_group_reference` | Check `/config/twinkly_group_candidate.json` against fresh reads and update the matching reference, backing up the old one. Requires `confirmation` equal to `REPLACE GROUP REFERENCE`. |
| `capture_3d_maps` | No inputs. Save original standalone 3D maps. A grouped 2D layout cannot supply the original 3D map. |
| `import_3d_maps` | Read CLI archives from `/config/twinkly_3d_import/by-mac/`. By default verify live identities and preserve existing maps. Optional `overwrite` backs up and replaces conflicts. Optional `allow_unverified` admits checksum-verified files from unavailable controllers. Either option requires `confirmation` equal to `IMPORT`. Known LED count mismatches remain blocked. |
| `verify_archives` | No inputs. Compare applicable local maps and identities with saved references. |
| `save_state` | Required `name`. Save controller responses and coordinates, replacing the named snapshot. Movie metadata does not contain animation frames. |
| `restore_state` | Required `name`. Compare the snapshot to live data and report a dry-run plan. No restore commands are sent. |
| `office_window_plan` | Required snapshot `name` and two controller names `left` and `right`. Save an equal-width two-window proposal with a one-window gap under the snapshot name plus `_office_proposal`. |
| `verify_cloud_session` | No inputs. Read installations using the [optional Twinkly cloud login](HOME_ASSISTANT.md#install-through-home-assistant-marketplace--hacs). This makes an HTTPS request to Twinkly and can refresh the locally stored tokens. |

## Display and network controls

For a display target, use the aggregate physical group light entity ID.
For example, the following limits the duration of manual brightness changes
on a group named Front. Replace the entity ID with your own.

```yaml
action: twinkly_area_state.configure_display
data:
  entity_id: light.twinkly_front
  profile:
    override_minutes: 30
```

| Action | Inputs and effect |
| --- | --- |
| `configure_display` | Required `entity_id` and `profile` object. Merge [schedule, brightness, movie and flourish settings](HOME_ASSISTANT.md#display-operating-hours) into the saved profile. Unspecified settings remain unchanged. See [all profile keys and defaults](../custom_components/twinkly_area_state/display_profile.py). |
| `clear_brightness_override` | Required `entity_id`. Resume scheduled brightness at the next eligible tick. The display stays off if already off. |
| `display_flourish` | Optional `entity_id` limits playback to one display. Optional `flourish` selects a named effect. Defaults to random selection on all eligible, enabled, playing displays during flourish hours. |
| `stop_display_flourish` | Optional `entity_id`, otherwise all applicable displays. End the flourish and return to normal playback. |
| `refresh_movies` | No inputs. While idle, re-read shared movie catalogues and update effect choices. |
| `resume_movie` | No inputs. Stop managed realtime streaming and resume native movies on all loaded groups. This can change what the lights display. |
| `rescan_controllers` | No inputs. Reload the entry and discover lights at saved addresses. Stops active shows. Legacy entries may also import native controller entries. |
| `start_network_soak` | Run a read-only latency test while idle. Optional `duration_minutes` accepts 15, 30, 60 or 120 (default 60). Optional `interval_seconds` accepts 2–60 (default 5). Alternates one and three workers and saves a private CSV under `/config/twinkly_soak_reports/`. |
| `stop_network_soak` | No inputs. Stop the current test and save partial results. |

## Shows and countdowns

Read the [programme guide](CHRISTMAS_SHOW_V3.md) for required lights, maps,
media files and speaker names. **Preparation can darken the lights and take
control of a speaker.** Wait for Ready before starting. A prepared session
expires after 15 minutes. A bare Start inherits the prepared settings.

| Action | Inputs and effect |
| --- | --- |
| `prepare_christmas_show` | Use the optional playback and show fields below. Validate the selected programme, warm the lights and stage the soundtrack if enabled. |
| `start_christmas_show` | Start a prepared show or prepare and play directly using the optional playback and show fields. |
| `prepare_countdown` | Optional playback fields. Stage the Landing digit sequence and optional spoken countdown. |
| `start_countdown` | Optional playback fields. Resume the prepared countdown or prepare and start directly. |
| `start_prepared_show` | No inputs. Start the ready show or countdown. Fails if none is ready. |
| `stop_christmas_show` | No inputs. Cancel preparation or playback, release owned audio and restore managed lighting. |
| `start_countdown_test` | Legacy alias of `start_countdown`, with the same playback fields and real lighting effects. |
| `stop_countdown_test` | No inputs. Legacy stop action for the shared session, including its lights and audio. |

| Optional field | Meaning and default |
| --- | --- |
| `audio` | Play audio, default true. Set false for a silent run. |
| `audio_base` | Speaker-accessible URL of the media folder. Supply this when using audio. Defaults to empty. |
| `brightness_pct` | Twinkly brightness from 0–100%, default 2%. Symphony requires 1–10%. |
| `volume` | Speaker level from 0 to 1, default 0.05. |
| `offset_ms` | Timing adjustment from −2000 to 2000 milliseconds, default 0. Positive values delay lighting. |
| `variant` | Show only. Choose `original` (default), `house_chase`, `elf_chase_v3` or `symphony`. |
| `house_brightness_pct` | Show only. House brightness from 0–100%, default 100%. Symphony house rehearsals require an explicit 1–25%. |
| `symphony_house` | Show only. Opt into Symphony house choreography, default false. |
| `symphony_car` | Show only. Leave false. Vehicle playback is disabled. |
| `guest_advance_ms`, `farewell_advance_ms` | Show only. Reserved vehicle timings from 0–3000 milliseconds each. Leave at 0. |

[Symphony](SYMPHONY_STATUS.md) supports limited rehearsals with a reviewed
season and matching output settings. Audible rehearsals need verified local
audio. Full-power Symphony playback remains disabled.

## Visitor features

These optional actions depend on the site's configured entities, including
`camera.approach`, `ai_task.openai_ai_task`, `tts.openai_tts` and a supported
speaker. Review provider privacy settings before enabling camera analysis.
The AI or speech provider may process images or text outside Home Assistant.

| Action | Inputs and effect |
| --- | --- |
| `match_visitor_colours` | No inputs. With colour matching enabled and the show idle, analyse a camera frame, display the detected colours or count on eligible lights and announce the result. Uncertain detections can be skipped. |
| `test_visitor_speaker` | No inputs. Speak a short phrase on the selected speaker while the show is idle, without capturing a camera frame. |
| `visitor_button` | No inputs. Apply the visitor schedule and enabled features. Attempt an eligible colour match or start the [Front-only button flourish](VISITOR_COLOURS.md#front-button-feedback) immediately on the playing display. |

# Twinkly Area Manager for Home Assistant

Control local Twinkly lights, schedule movies and brightness, and keep private
copies of LED layouts. Area Manager creates a light for each verified controller
and aggregate lights for complete physical groups. It can stream effects to
individual controllers. The built-in Twinkly integration is optional.

[Download the latest release](https://github.com/B-Hartley/twinkly-api-tools/releases/latest) · [Action reference](ACTIONS.md) · [Bronze checklist](../custom_components/twinkly_area_state/quality_scale.yaml)

## Manual daylight control for indoor displays

In Display Settings, select the indoor group and enable **Allow manual switch-on in daylight during display hours**. Leave daylight protection enabled. The equivalent profile setting is `allow_manual_daylight: true` and defaults to false for every group.

A direct turn-on of the group light (including a service call) can then play in bright conditions. Automatic startup still checks the outside light level. The exception lasts only for the current session, ends on manual Off or at the normal display cutoff, and does not survive a restart. Manual Off pauses automatic startup until the next scheduled start.

## Before you install

- Use an administrator account on a current Home Assistant installation. The v0.4.0 release was tested with Home Assistant 2026.10.4 and 2026.12.2 using simulated devices.
- Connect RGB or RGBW Twinkly controllers to your network using the Twinkly app. Reserve their addresses in DHCP. Power on every selected controller, including every member of a physical group.
- Allow Home Assistant to reach controllers over local HTTP (TCP 80) and UDP 7777 for realtime effects. Use trusted networks with private IPv4 addresses in `10.0.0.0/8`, `172.16.0.0/12` or `192.168.0.0/16`. Keep controller ports private.
- The integration checks only the addresses you supply or select. You can use local lights without a cloud account, MQTT broker, speaker or camera. Some optional shows and visitor features expect specific maps, media, entity names and AI or speech services. Review [the action reference](ACTIONS.md) before using them.

## Install through Home Assistant Marketplace / HACS

1. Open **HACS → ⋮ → Custom repositories** in Home Assistant. If you use the Marketplace interface, open **Settings → Marketplace → Custom repositories**.
2. Add `https://github.com/B-Hartley/twinkly-api-tools` with type **Integration**.
3. Download **Twinkly Area Manager** and choose the latest release. Restart Home Assistant.
4. Open **Settings → Devices & services → Add integration → Twinkly Area Manager**.
5. If the built-in Twinkly integration has controllers, select the ones you want or choose **Enter IP addresses manually instead**. The imported addresses are saved separately from the native entries.
6. In manual setup, enter **Controller name** and **IPv4 address** for one controller. For several controllers, leave those fields blank and paste a list like this into **Controller list (JSON)**.

```json
[
  {"name":"Garden","ip":"192.168.1.50"},
  {"name":"Porch","ip":"192.168.1.51"}
]
```

7. Submit the form. Each name, address and controller MAC must be unique. Setup reads the controller identity, LED count and pixel format without changing playback. If a check fails, correct the address or restore connectivity and resubmit.
8. Open the integration and check **Display status** for discovered controllers. All controllers share one Area Manager entry. To add more, go to **Configure → Manage controllers** and edit the complete list. Use **Test connectivity only** to check without saving. Saving verifies the whole list and reloads the entry after changes, so stop any shows first.

For a manual install, extract the attached `twinkly-area-manager-0.4.2.zip` from the [v0.4.2 release](https://github.com/B-Hartley/twinkly-api-tools/releases/tag/v0.4.2) into your Home Assistant configuration folder. Check that `custom_components/twinkly_area_state/manifest.json` sits directly under that folder. Restart and follow steps 4–8. The ZIP includes the integration and bundled dashboard code. Standalone CLI scripts, example configurations and external audio are separate.

**Optional cloud login** is under **Configure → Twinkly cloud login**. Enter the email and password for your Twinkly account to enable cloud checks over HTTPS. Home Assistant stores access and refresh tokens privately and discards the password. Select **Forget saved cloud session** to erase the tokens. Windows CLI credentials are separate.

## Update an existing installation

1. Make a private Home Assistant backup. Stop shows, live effects and network tests.
2. In HACS, open **Twinkly Area Manager → Redownload** and choose **v0.4.2** or a later stable release. If you previously followed `main`, switch to the tagged release. For a manual install, replace the component directory with the one from the release ZIP.
3. Restart Home Assistant. Your existing entry, controller list, entity IDs and mapping archives are retained. Review **Display status** after restart. Legacy entries can still import native controllers until you save an explicit list.
4. If every controller is unreachable, Home Assistant retries automatically. Check power, DHCP addresses and firewall rules. You can still browse saved previews during retry. A persistent identity or list error needs correction in **Configure → Manage controllers**. A previously enabled maintenance lock prevents startup probes and controller edits until you turn it off.

## Remove the integration

1. Stop shows, scheduled playback and network tests. Turn off **Maintenance mode** so Area Manager can restore native Twinkly entries that it disabled. Check those entries before continuing.
2. Make a backup if you want to keep your maps, profiles or season history. Remove any Area Manager automations, cards and dashboard resources you added.
3. Open **Settings → Devices & services → Twinkly Area Manager → ⋮ → Delete** on the entry. This removes its entities and saved cloud tokens. Controller firmware, device mappings and Twinkly cloud groups are unchanged.
4. Remove the integration in HACS, or remove only the manually installed `custom_components/twinkly_area_state` folder. Restart Home Assistant.
5. Local map archives, entry-specific history, diagnostics, imported files and soak reports can remain in the configuration directory. Keep backups private. A new entry has a new ID and will not automatically reconnect to entry-specific profiles and seasons.

## Return a display to automatic brightness

The Display Settings card shows current and scheduled brightness and the
remaining manual brightness override. Press **Resume automatic brightness**
to clear that display's override without turning it off or changing its movie.
The next eligible scheduler tick applies the configured brightness; active
flourishes and shows retain their normal control, and off displays stay off.
The configured duration for future manual overrides is unchanged.

The same action is available in Developer Tools → Actions:

```yaml
action: twinkly_area_state.clear_brightness_override
data:
  entity_id: light.twinkly_front
```

For the conservatory, use `light.twinkly_conservatory`. The Display Settings
card also exposes all four daylight delay and minimum dwell settings. Existing
saved profiles are retained. Refresh the browser after updating the bundled
dashboard resource; no dashboard YAML changes are needed.

Profile changes are saved before being applied, and overlapping partial updates
are serialized with scheduler ticks. The dashboard sends only edited fields,
so unrelated settings changed by another client are not overwritten.
Brightness-only changes do not restart
the movie rotation timer or daylight confirmation. A changed daylight policy
starts a fresh confirmation while retaining the existing minimum dwell time.

If a saved profile is invalid, automatic scheduling and daylight blocking for
that display are suspended; manual operation remains available. Review the
warning and explicitly save corrected settings for that display. Saving
another display preserves the invalid record. If the entire profile store
cannot be read, all automatic profiles are suspended and saves are refused
until the store is recovered and Area Manager is reloaded. This avoids
silently replacing previously saved settings with defaults.

## Display operating hours

With automatic movie rotation enabled, the period from morning start (inclusive)
to evening end (exclusive) is the permitted display window. A running native
movie or scheduler-owned flourish is switched off outside those hours, even
if a manual brightness override is active. Failed overnight shutdowns retry
with backoff and do not authorize a next-morning restart. An off display stays
off unless **Automatic startup within display hours** is enabled for that
display. Existing profiles default to startup disabled; enable it individually
in Display Settings. An off display within its operating hours shows a prominent
warning if automatic rotation is enabled but automatic startup is disabled.
The warning is read-only and does not override a manual Off hold, pending
resume or daylight protection. Enable Automatic startup in General and save
if automatic starts are wanted. When enabled, the scheduler starts a stored movie at the
scheduled brightness during operating hours, only after confirmed darkness
below the switch-on threshold (or with daylight protection explicitly disabled).
The controller must report mode off during read-only preflight. External
playback, unavailable controllers, maintenance and shows are not interrupted.

An explicit group Off pauses startup until the next morning or evening start
for that display, including weekend times. A successful On clears the pause early.
For a 06:30 / 15:30 profile, Off at 04:10 allows the 06:30 start. Off at 06:35
allows the 15:30 start. Off at 20:00 allows the next morning's start.
Daylight and playback checks still apply. Display Status shows the local expiry
in `manual_off_until` while paused. On upgrade, an active date-only pause lasts
until the next start after the upgrade. The pause is stored
separately from profiles and survives a reload or restart. If pause storage
cannot be read or written, new automatic starts are suspended and a warning
is shown; a failed write cannot guarantee persistence across restart.
Daylight resumption only applies to the current daylight suspension.
Failed daylight resumes retain the owned movie and report scheduler failure
counts and retry timing. The first retries wait at least one minute, with the
usual bounded backoff up to five minutes for repeated failures. Only transport
errors extend the transport-failure timer, and a successful resume clears the
failure and retry state. A brighter reading or temporary group error does
not discard a pending resume's retry deadline. Changing saved movie timing
also cannot bypass the communication backoff. Pending daylight resumption
still blocks automatic integration reload.
Each display's startup diagnostic also records its last successful scheduler-owned
automatic start or daylight resume (source, completion time and movie). Display
Settings presents this separately from the current startup gate. It is runtime
history only: it resets on integration reload, is not inferred from an already
playing movie, and is not proof of current physical illumination.
Shows, maintenance and manually controlled realtime effects retain their own
lifecycle; disabling automatic rotation also disables this cutoff and startup.

## Independent weekday and weekend schedules

Each display keeps its existing daily timing and brightness profile unless
**Use separate weekend schedule** is selected. Saturday and Sunday then use
the weekend overrides; Monday to Friday use the original settings. Any empty
weekend time or percentage inherits the corresponding weekday value. Both
resolved schedules must have strictly increasing brightness times, valid
brightness percentages and a valid flourish window.

Automatic startup, daylight protection, movie selection, flourish duration
and manual-Off holds remain independent per display and shared across that
display's two schedules. The integration uses Home Assistant's local date,
not the browser timezone. The live dashboard shows today's effective schedule
and flourish window. No additional automations or dashboard YAML are required.

For example, to start the Front later at weekends without changing its
weekday schedule (only an illustration, not a default):

```yaml
action: twinkly_area_state.configure_display
data:
  entity_id: light.twinkly_front
  profile:
    weekend_enabled: true
    weekend_morning_start: "08:00"
    weekend_morning_peak: "09:00"
    weekend_evening_end: "23:00"
```

Set an override to null to inherit again. Disabling the weekend schedule
retains its overrides for later use.

## Playback recovery ownership

Daylight resume and opt-in startup both confirm physical mode off immediately
before starting a movie. An explicit aggregate light command supersedes a
queued daylight resume. House-light restoration and queued flourish cleanup
recheck ownership before changing controller playback. A controller whose
topology has changed is marked `rescan_required`; a released external stream
is marked `external_control`. Automatic actions stop for that group while
the other display can continue.

An unsuccessful movie start followed by an unsuccessful off is treated as
uncertain physical state, not as confirmed idle. Use explicit Off to retry
cleanup; automatic startup will not overwrite that state. Disabling a
profile pauses unresolved flourish restoration without silently discarding it.
A later explicit playback command or re-enabling the profile resolves the
pending intent under the controller lock.

## Safe reload and unload

The integration suspends new playback, capture, visitor and maintenance
operations before draining its background workers. Unload attempts cleanup of
every independent group even if another controller, speaker or house-light
cleanup fails. Healthy native movies and relinquished external playback are
not switched off by group teardown. Owned realtime streams and unresolved
flourish recovery are closed after topology validation.

If cleanup or platform unload fails, the entry remains suspended with its
unresolved cleanup state retained. The Display Status sensor reports
`unload_pending` and `unload_errors`. Restore the unavailable devices or
storage, then retry the integration reload from Home Assistant. Successful
unload removes the service registry and entry data. No automatic show restart
is attempted.

## Realtime startup and scene replacement

Combined controller commands preflight all new streams before changing
playback. If an activation fails or is cancelled, only groups that actually
claimed a new session are rolled back. A group that never began activation
retains its previous playback and recovery intent. A failed replacement of
an active stream preserves its existing renderer, recovery token and scene
until a complete replacement succeeds. Confirmed topology loss is never
rolled back into an old local lighting state.

New frame workers are created inside the startup transaction: if task
creation fails, started workers are cancelled and joined and claimed streams
are rolled back. For already interrupted native playback, the existing
conservative rollback policy remains unchanged; the integration does not
guess a previous movie or brightness. Controller communication and physical
playback should still be validated on the installed hardware.

## Diagnosing automatic startup

For an optional proactive notification, import the
[automatic startup configuration check blueprint](../examples/display_startup_check_blueprint.yaml)
through Settings > Automations & scenes > Blueprints. Choose the Display Status
sensor and the aggregate lights you expect to start automatically, and a check
time before the display starts (default 15:00 local time). Create an automation
from the blueprint. The default action creates or updates one persistent Home
Assistant notification on a failed check; dismiss it after correcting the
configuration. No notification is created when the selected policies are healthy.
Alternatively choose your own notification action and use
`{{ twinkly_startup_message }}` as its message. The daily check is configuration-only:
it does not verify LEDs, current daylight eligibility, temporary holds, or whether
Home Assistant was online at the scheduled check time. No lights or profiles
are changed. This requires integration 0.3.89 or later.


The Display Status sensor also exposes `startup_configuration`, a mapping from
physical group entity IDs to `automatic_start`, `manual_start_only`,
`scheduling_disabled`, `invalid` or `storage_unreadable`. This reports the
configured policy even while a movie is playing or outside operating hours.
It is not an assertion that automatic startup is currently eligible or that
the physical LEDs are on. A manual Off hold does not change this policy.
Groups absent from the map are not currently managed; do not interpret an
empty map or unavailable sensor as successful configuration. Display Settings
shows this saved startup policy separately from the current startup gate,
including while the display is playing or outside scheduled hours. With older
integrations the card derives the policy only from explicitly reported profile
flags; it does not assume an absent setting is enabled.

For example, a Home Assistant template can monitor a required display's
configuration before the evening window:

```jinja
{{ (state_attr('sensor.twinkly_area_manager_display_status', 'startup_configuration') or {}).get('light.twinkly_front') != 'automatic_start' }}
```

Display Settings and the per-display `startup` attribute of Display Status
explain the current startup gate: opt-in state, manual Off, operating hours,
lux validity, darkness confirmation/dwell, playback ownership, missing movies
or retry backoff. These are read-only diagnostics, not a command or proof of
physical mode. "Eligible" still requires the controller's read-only mode
check. Daylight resume retains its existing movie intent if the sensor is
unavailable or too bright, including if the reading changes during preflight.
A confirmed external playback refusal supersedes the pending resume.

The separate per-display `playback` diagnostic reports tracked native,
realtime or flourish output, uncertain state, released ownership or no
tracked playback. It shows pending shutdown/restoration/resume work and
retry delay separately from startup eligibility. A paused restoration is
labelled explicitly. These are local integration observations, not proof
that every controller or LED is displaying the intended output.

Follow the [hardware acceptance checklist](HARDWARE_VALIDATION.md) when
validating an installed release; offline test results are not a substitute
for observing the actual LEDs and speaker.

## Home Assistant UI / actions

The [action reference](ACTIONS.md) lists all 30 actions, their inputs and effects.
Five of them also appear as buttons on the **Twinkly Area Manager** device.

| Button | Action | What it does |
| --- | --- | --- |
| Capture layout diagnostics | `twinkly_area_state.capture_layout_diagnostics` | Collect private raw layout responses for troubleshooting |
| Capture groups | `twinkly_area_state.capture_groups` | Save discovered local master/slave grouped 2D coordinates and installed movie/playlist metadata; optional `group_uid` selects one group, omit for all |
| Capture 3D maps | `twinkly_area_state.capture_3d_maps` | Save original 3D maps only when controllers are truly standalone and currently using 3D |
| Import 3D map archives | `twinkly_area_state.import_3d_maps` | Import verified CLI map references from the local configuration folder |
| Verify maps and groups | `twinkly_area_state.verify_archives` | Check the applicable saved layouts against current local controller data |

They operate through the Twinkly **local REST API only**, without modifying light, grouping, cloud or movie settings. The local login/verify handshake uses POST as required by the Twinkly API. Captured mappings and metadata are stored privately in HA's `.storage/twinkly_area_state.states` and belong in your HA backup.

The previously available `save_state`, `restore_state` (read-only comparison), and `office_window_plan` (non-destructive proposal) actions remain.

The HA capture **does not validate Twinkly cloud Area membership**. Use the companion CLI to verify cloud and local geometry together before changing groups.

## Controller discovery and automatic recovery

Use **Settings → Devices & services → Twinkly Area Manager → Configure →
Manage controllers** to review the complete controller inventory. Test
connectivity without saving first. An explicitly saved list is authoritative:
the integration will not silently re-add removed controllers from native
Twinkly entries. Confirm removals or IP changes before saving. Older
installations retain native inventory migration until explicitly saved.

The **Display status** sensor includes a discovery snapshot: the number of
configured, managed and unavailable controllers, individual discovery stages,
physical groups, and combined bush availability. This is the result of the
last discovery, not a continuous connectivity heartbeat.

- Discovery separates status/transport, hardware identity, authentication and
  group validation failures. Use the reported stage to select the next check.
- Once a controller or physical group has been verified, its saved identity
  can keep the corresponding entity present but unavailable during a later
  discovery failure. A cached identity does not authorize playback.
- Both halves of a combined bush must resolve unambiguously to distinct
  verified controllers before the combined light can be controlled.
- Check the controller's power, static DHCP lease and HA-to-controller network
  path if discovery fails. A changed MAC, incomplete group or conflicting
  inventory requires investigation, not repeated automatic playback attempts.

When no controllers respond at startup, Home Assistant handles retries for the whole entry. When at least one valid controller responds, Area Manager loads and handles partial discovery failures. After a 60-second
startup grace period it may issue one read-only controller status probe per
minute, rotating between eligible transient failures. A valid response can
trigger an integration reload, subject to the persisted one-hour reload
cooldown and current safety checks. It does not automatically retry identity,
authentication or group-configuration problems. It waits while native
playback, a show, maintenance or outstanding display transitions are active.
The last discovery probe is reported in Display status.

The sensor's `recovery` attributes also report the current first safety gate
(`reload_blocker`), the remaining persisted cooldown in seconds
(`cooldown_remaining_seconds`), whether a native-playback transport failure
has reached the reload threshold (`transport_failure_threshold_met`), and the
number of eligible missing controllers (`discovery_probe_candidates`).
A null blocker alone does not mean a reload is needed. For example,
`display_transition_or_override` means an outstanding playback transition
must finish first; `controller_io` means the shared controller lock is busy;
`reload_cooldown` means the persisted cooldown has not elapsed. Other gates
include suspended scheduling, unsaved manual holds, show or house activity,
soak/visitor activity, maintenance and active streams or group errors.
These are read-only policy snapshots, not live probes. A discovery candidate
count does not override the probe interval, and may change as playback or
controller identity changes. Display Settings shows this entry-wide recovery
summary in plain language on each display card, separately from that group's
playback and controller health. Older integrations omit the new policy summary
rather than assuming recovery is safe; reported recovery-storage errors remain
visible.

For a manual rediscovery, stop active shows and virtual playback first,
then use Developer Tools → Actions → `twinkly_area_state.rescan_controllers`.
This reloads the integration. Do not deliberately interrupt working playback
merely to test recovery.

For more detailed read-only endpoint diagnostics, use
`twinkly_area_state.start_network_soak` and its Network soak status sensor.
The report separates transport, authentication, API, unsupported and skipped
checks. Authentication latency is excluded from controller endpoint latency
averages. Use `twinkly_area_state.stop_network_soak` to stop the diagnostic.

## Layout response diagnostics

If **Capture groups** or **Capture 3D maps** fails with malformed JSON, press
**Capture layout diagnostics** on the Twinkly Area Manager device.

This saves **exact raw response bytes** for `GET /xled/v1/led/layout/full` and
a companion metadata file per configured physical controller. Files are written
to `/config/twinkly_area_diagnostics/`, accessible through Home Assistant's
File Editor, Samba share, or SSH. Each is uniquely timestamped, at most 1 MiB,
and saved with private file permissions where supported. Responses from login,
verify and other endpoints are never dumped.

The raw layout file may contain **private LED positions** and hardware-related
data. Review it before sharing. The saved metadata lists HTTP status, body size,
content type, and parsing error; it does not contain tokens or request headers.
The action never changes any light settings.

## Branding

Since Home Assistant 2026.3, custom integrations can [ship their own brand images](https://github.com/home-assistant/brands#readme). Area Manager includes normal and high-resolution icons in `brand/`. Home Assistant also uses these as fallback logos.

The [Bronze checklist](../custom_components/twinkly_area_state/quality_scale.yaml) is a project self-assessment against the Home Assistant developer rules. This HACS custom integration has no official Home Assistant Core quality-scale rating.

## Group and Ungroup (companion Windows CLI)

**Not yet exposed as Home Assistant buttons.** Group/ungroup require the unofficial
Twinkly cloud API, authenticated account access, private source archives, and
multi-step confirmations. A HACS install contains only the HA component, not
the root-level Windows scripts. It would be unsafe to expose working-but-unattended
cloud mutations from HA without a supported credential and recovery architecture.

On the Windows machine with the repository, private `private-area-plan.json`, DPAPI
Twinkly session and immutable 2D/3D archives:

```powershell
git pull

# Read-only, including cloud verification:
python .\area_manager.py verify

# Capture the currently verified grouped 2D Area:
python .\area_manager.py capture-group

# Capture currently standalone 3D controllers from local config:
python .\area_manager.py capture-3d --devices ".\devices.json" --names "Office Left" "Office Right"

# From GROUPED to STANDALONE, read-only preflight first:
python .\area_manager.py ungroup --group "Office Group"

# One-way ungroup, only with explicit acknowledgement and operator checkpoints:
python .\area_manager.py ungroup --group "Office Group" --check-movies --execute --acknowledge-risk --confirm-group "Office Group"

# From STANDALONE to GROUPED, read-only preflight first:
python .\area_manager.py group --group "Office Group"

# One-way group with explicit operator checkpoints:
python .\area_manager.py group --group "Office Group" --execute --acknowledge-risk --confirm-group "Office Group"
```

Do not run both commands automatically. **Never rerun after an ambiguous or partial cloud write**: inspect the private backups and live preflight first. Uploaded movies survived the Office round trip on the tested hardware, but the raw movie RGBW frames remain unbacked up. Group/ungroup is currently limited to **exactly two controllers** with previously verified geometry and cloud metadata.

## Next stage to enable full Group / Ungroup buttons

A dedicated, permissioned cloud executor with a HA-supported account-authentication flow, idempotency protection, operation journal, emergency recovery, and a positive confirmation interaction must be built and tested. It should reuse the same validated Python group operations, not duplicate or modify the built-in Twinkly light integration. Until then, no destructive HA button is registered.

## Security and limitations

- Snapshot and archive contents include device MACs and LED positions; keep HA backups private.
- Effects are identified by UUID/metadata only; their actual RGBW movie frames aren't backed up.
- 3D captures must come from real, independent 3D mappings or separately verified saved references.
- Group capture is **local-only** in HA; cloud validation belongs to the companion CLI.
- Capture and verify actions are safe to repeat; actual grouping changes always require deliberate confirmation.

### Private effect previews (0.4.6)

Install the contents of the preview builder's public output in
`/config/twinkly-preview-cache/`, outside www. Keep the source downloads separate.
On startup the integration moves a complete legacy www/twinkly-preview-cache
directory there if the destination is absent and every file belongs to the
index. If there is a conflict it logs a warning and leaves the original intact.
Refresh the dashboard after the upgrade. Live Show and Simulation both use
the authenticated Home Assistant WebSocket. Explicit custom same-origin
locations remain the responsibility of their operator.

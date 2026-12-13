# Hardware acceptance checklist

Use this checklist on the installed integration, preferably with an observer
at the displays. Automated tests exercise mocked controller I/O; they do not
certify the physical installation. Do not run a show, change a controller map,
or interrupt networking merely to collect a baseline.

## 1. Read-only baseline

- Record installed integration version and Marketplace commit, Home Assistant
  local date/time, discovered/managed/unavailable counts and recent Twinkly log
  warnings. The discovery count is a snapshot, not a live heartbeat.
- For each physical display, record profile enablement, auto-start and weekend
  opt-in, today's effective schedule, startup reason, current illuminance,
  daylight block, manual-Off hold, actual and scheduled brightness, movie,
  override, communication failures and retry time.
- Check that the configured inventory matches the real controllers. Do not
  enable startup or change saved settings as part of this baseline.

## 2. Ordinary display and manual control

During the permitted window, choose an existing stored movie deliberately
and observe its physical playback across all members. Confirm the next
rotation changes the movie and follows the profile's brightness. Apply a
temporary brightness override, then use Resume automatic brightness; the
movie should continue without an off/on interruption. Test each display
independently. Record any member that does not follow the aggregate state.

## 3. Schedule and daylight

Only enable automatic startup on the display you intend to test. Verify
that valid darkness and the configured confirmation period are required,
and that a manual Off pauses automatic startup for that day. Recheck the
hold after an ordinary Home Assistant reload. Explicit On clears the pause.
Observe the real evening cutoff and, if opted in, next morning startup.
Ordinary movie rotations queued before a cutoff must not begin their writes
after it. A newer manual command or flourish request supersedes an older
queued rotation; changing automatic-start enablement restarts darkness
confirmation rather than crediting time spent disabled.
Do not alter the host clock or falsify the production illuminance sensor.
When testing a weekend override, record both the effective weekend schedule
and the return to weekday settings. If no separate weekend schedule is
desired, leave the option disabled.

## 4. Flourish and Symphony

Use a suitable display window and observer. Start and stop a flourish
while an ordinary movie is running, checking that the movie and brightness
return. Check hourly flourish cancellation and independent display behaviour.
Before preparing Symphony, use its read-only readiness panel. Confirm the
active season and revision, and enter the same soundtrack base URL as Prepare
(the HTTP(S) /local/ folder containing christmas_symphony.mp3). The check
validates the installed file size and SHA-256 checksum, not network delivery
to Sonos. A missing or unverified file blocks audible readiness but does not
block a silent rehearsal. Check speaker availability and volume separately.
Prepare a Symphony programme and verify the speaker is silent until Go.
Observe an entire performance and confirm its intended final state, house
light restoration and speaker volume. Use Stop if anything is unexpected.
Do not treat successful browser simulation as physical playback verification.

## 5. Seasonal remapping

Keep the working season under its existing name. Load its instrument
assignments, enter a different season name and save a draft. Assess saved
profile compares its recorded bindings with the currently loaded maps,
reports missing/incomplete 2D fixtures and overlapping selections, and
checks geometry and physical-binding fingerprints. It does not save, review,
activate or write to controllers. A matching fingerprint cannot establish
that lights have not been physically rehung. Always check orientation and
membership visually before confirming review and activation. Saving over
the active profile deactivates it; prefer a new name to preserve the old one.
New saves retain the selected ordered 2D coordinates and role aliases locally
under the season name. For a legacy profile, use Archive matching maps before
rehanging the lights: the existing geometry and physical-binding fingerprints
must both match. Preview saved maps uses that season and revision, without
current hardware or activation. Return to Load current maps before editing
or approving a live mapping. Saving over a name replaces its archived
geometry, so use distinct names to retain both layouts. Historical previews
use the current score and effect library, not a frozen soundtrack or renderer.
Compare saved maps selects two distinct archived seasons on one timeline, optional soundtrack and brightness setting. Both canvases display the same score frame and fit their own bounds independently, not at a common physical scale. On narrow screens they stack vertically. Check seeking, pause/resume and finale cleanup on both canvases. Comparison never activates either season.

## 6. Recovery and reload

Observe natural communications interruptions if they occur. Record the
affected controller, error, retry delay, ownership and eventual outcome.
A pending flourish restoration must not restart native playback if the
display cutoff, daylight block or a newer manual command supersedes it
during read-only validation. Preserve its pending cleanup until the next
valid decision. A failed flourish startup superseded by a manual command or
new flourish must not reinstate the old scheduler retry or failure counters;
a failure belonging to the current request still receives ordinary backoff.
Authentication rejections and malformed controller responses retain ordinary
retry backoff but must not accumulate the transport-failure timer that can
authorize automatic integration reload. A non-transport failure resets that
continuous timer.
The same checks apply to the first restoration attempt
when an active flourish ends. If deferred before its stream is detached,
keep its cleanup token; if deferred during master validation, keep the
pending native recovery. Automatic start and daylight resume re-evaluate
brightness if a ramp changes during preflight. A failed daylight shutdown
retains its generation-scoped cleanup even if the lux reading falls before
the retry. Do not grant a daylight resume after a local date change or while
a manual Off hold is active.
A replacement flourish accepted while an older effect is finishing must
survive that effect's cleanup and required recovery, including retry backoff.
Keep the original request deadline; recovery must not extend it. Once native
recovery completes, a still-valid replacement may start on the next scheduler
tick. Expiry, Stop, daylight, disabled scheduling and operating-hour cutoffs
cancel the queued request. A request received during a committed off write
must not reappear when ordinary daylight playback later resumes. The
flourish command rejects requests during an owned pending native or
recovery shutdown, even if darkness returns before the off retry. A
native shutdown clears the earlier queued effect before any off write;
an unaffected display can still accept an all-display flourish.
Never replace/unplug a controller during a performance. Test a routine
reload with ordinary native playback, then check discovery, logs and
scheduled control. A healthy native movie should not be stopped by group
teardown alone; an owned show may have its own cleanup. If unload is refused,
inspect unload_errors, resolve the reported cleanup issue and retry. Do not
force-delete the integration to bypass pending restoration.

## Record results

For each check record date/time, version, display, expected/observed result,
pass/fail/not run, and the relevant status/error. Retain the last working
configuration and avoid conflating discovery, controller response, Home
Assistant entity state and actual illumination. A test is complete only
when its relevant physical outcome has been observed.

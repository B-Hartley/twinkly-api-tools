# Symphony implementation and review status

This page describes the implementation reviewed on 14 December 2026. The full
[design in issue #80](https://github.com/B-Hartley/twinkly-api-tools/issues/80)
remains the acceptance checklist; it includes work that is not implemented yet.

## Available now

| Area | Current behaviour |
| --- | --- |
| Score and renderer | A deterministic 240-second score, twelve instrument presets, mapped countdown at 185–189 seconds, and finale at 190 seconds. Live Symphony and browser frame chunks use the same Python renderer at 15 fps. |
| Geometry and seasons | Saved group 2D maps, role assignments, versioned local season profiles, explicit review/activation, and geometry/physical topology fingerprints. Prepared sessions reject changed dependencies. |
| Browser rehearsal | Symphony in Live House plus the separate Symphony preview and instrument cards. Browser audio supplies the audible preview clock; silent playback uses a monotonic clock. Loading, seeking and simulated room/car cues do not issue physical commands. |
| Physical rehearsal | Explicit Prepare/GO with silent or checksum-verified narrated audio, Twinkly brightness from 1–10%, and optional house lighting from 1–25%. Full-power Symphony and car participation remain blocked. |
| Reporting | Transport frame counts, partial-run indication, clock correction, restoration/shutdown outcomes and ten locally persisted rehearsal reports. These describe intended output and completed operations, not measured LED receipt. |
| Distribution | All six dashboard modules are generated into the integration's frontend bundle. See the [bundle migration guide](../examples/BUNDLED_DASHBOARD_INSTALL.md). |

The separate instrument card supports browser auditions. A general physical
instrument audition/preset-editing workflow is not complete.

## Review fixes

The regression tests added with this review reproduce the earlier failures:

- **Action metadata:** an overwrite option was mis-indented under the countdown
  Stop description, making the integration's service YAML invalid. It now
  belongs to group capture, matching the backend schema. CI parses this metadata.
- **Final brightness:** overlapping roles on one fixture could add above the
  selected rehearsal limit. The completed scene is now scaled once after
  composition, including the countdown override. RGBW white channels stay zero.
  Solo auditions and score tracks share the same final byte-scaling contract.
- **Preview clock:** delayed frame requests could starve the mapped display;
  silent playback could stretch the score by resetting its epoch. The preview
  now follows the current clock, uses buffered canonical frames, and catches up
  when a request is late. Completion clears the simulated output.
- **Live room display:** reconstructed house brightness was calculated but
  ignored by the room glow. The glow now reflects the selected cap and redraws
  when only brightness changes.
- **Interrupted cleanup:** cancellation and renderer failures could wait for
  controller shutdown before stopping the owned soundtrack. The show lifecycle
  now coordinates audio cleanup before joining slow controller cleanup.
- **Season ownership:** save/review/activate could race preparation or change
  an owned season. Mutations now share the show lifecycle lock and reject an
  owned or incompletely cleaned-up session. Read-only listing stays available.
- **Persisted report display:** after a restart, the readiness card now uses the
  latest saved rehearsal when no current in-memory report exists. Configuration
  changes and either order of card/configuration initialization refresh it.
- **Restoration reporting:** a successful handover no longer claims that an
  unknown previous scene was restored. Reports distinguish restored scenes
  from groups intentionally left off because their previous scene was unavailable.

These fixes do not establish physical synchronization, controller throughput or
restoration performance. Those still need a bounded local rehearsal on the
installed hardware.

## Installation and rehearsal

Update the integration and restart Home Assistant. For dashboards still using
individual `/local/*-card.js` resources, perform the one-time migration in the
[bundled dashboard instructions](../examples/BUNDLED_DASHBOARD_INSTALL.md).
Subsequent integration updates carry the matching JavaScript; fully reload the
browser or app after updating.

For Sonos, install the soundtrack separately under Home Assistant's `www` directory.
See [audible rehearsal](../examples/symphony-audible-rehearsal.md) for the MP3,
URL and Prepare options. The readiness check does not start playback and does
not replace a physical check of speech, countdown, emergency stop and handover.

### Review a release and its rehearsal settings

1. As a Home Assistant administrator, open `custom:symphony-preview-card`,
   load the current maps and assign the roles. To keep a working season
   available, load it and enter a different name for the draft.
2. Open **Rehearsal settings for this draft**. Enable **Lock settings** to
   specify the Twinkly level, optional house level and whether audio is on.
   Audible settings include speaker volume in whole percentage points
   and a lighting offset. The speaker URL stays out of saved profiles.
   Leave the lock off for the existing adjustable rehearsal workflow.
3. Choose **Save draft / copy**. Check the maps, orientation and assignments.
   Select **Use saved lighting levels** to simulate the selected levels. The
   room display is approximate. Browser audio volume and timing remain
   independent of Sonos volume and physical latency compensation.
4. Choose **Confirm map review**. Check the release, soundtrack checksum and
   settings in the confirmation, then **Activate reviewed**. To change or
   remove a lock, save and review a new revision.
5. In the readiness card, match the house selection and check the active
   revision. Supply the locked values to Prepare or a one-call Start.
   GO inherits the prepared settings. An audible rehearsal rechecks the
   installed MP3 after warm-up and before GO. A changed release, physical
   mapping or locked speaker level requires preparing again.

Previously reviewed flexible seasons remain usable. Neither review nor
activation starts playback, raises the brightness limits or enables the car.

### Rehearse a saved revision

Use **List profiles**, enter a name and optional revision number, then
choose **Preview saved maps**. **Compare saved maps** accepts a second
season or a different revision under the same name. Play or seek to see
the comparison of role assignments, LED counts and ordered coordinates.
The two canvases fit their maps independently. Matching coordinates cannot
confirm a physical rehang or prove the lights still face the same way.

**Load saved version’s soundtrack** appears for the exact bundled release.
The administrator-only request verifies the packaged MP3 against its
release length and SHA-256, then transfers bounded chunks. Playback starts
only on **Play**. Switching revisions clears the bundled track. A manually
chosen file is labelled unverified. **Use silent preview** removes the
browser audio. In a comparison the primary season supplies house cues and
the optional bundled audio. Neither panel sends physical commands.

Use **Previous frame** or **Next frame** to inspect the 15 fps output.
Repeat ranges use whole seconds and exclude the end point. For example,
185 to 190 repeats the five countdown digits and stops before the finale.
Choose ¼×, ½× or 1× speed. Loading, seeking, looping and changing speed
operate in the browser, including when audio is present.

## Remaining design work

1. **Independent fixture previews.** The Instrument Library now discovers
   valid saved 2D fixtures independently of the full Front/V3 map, including
   panes and other archived groups. Complete topology is still validated;
   missing individual maps do not prevent other auditions. Combined aliases
   require all constituent maps, and duplicate archived fixture keys are
   excluded. Full-show previews retain their complete-map requirement.
   General physical auditions and preset editing remain separate work.
2. **Revision manifests.** New season drafts pin the current score, instrument
   library, rendering-source content identifiers, house cues, soundtrack
   checksum/size and output contract, independently of geometry. CI checks
   the renderer source identifiers against the shipped files. A changed or
   unpinned revision cannot be reviewed, activated or prepared for live use;
   save and review a new draft explicitly (use a new season name to keep
   the previous active season available for live use). Existing unpinned archives remain viewable as labelled
   current-score simulations. The original 1.0.0 renderer and house timeline
   are now retained as a frozen, bundled release. An exact manifest match
   permits historical simulation even when the current renderer has changed;
   unrecognized releases still refuse simulation rather than substitute newer
   code. Historical rendering never permits physical playback and never
   imports code or module names from stored profiles. CI verifies the frozen
   source identifiers independently of the current release. Comparison uses
   each selected revision's renderer; the shared house view follows the
   primary revision. The matching 1.0.0 audio is retained alongside its
   renderer. Future releases need their own renderer and audio entries.
   Physical approval currently covers limited rehearsals only.
   Content identifiers are conservative: even a source-only refactor requires
   updating the manifest and reviewing a new draft. For each changed file, use
   `git hash-object custom_components/twinkly_area_state/<filename>` and update
   `symphony_revision.py` deliberately. The audio checksum remains a SHA-256
   verification of the separately installed release.
3. **Annual remapping and saved history.** Saving a new revision under the
   same season name retains the exact previous profile, including ordered
   geometry, review status and pinned show revision. Earlier revisions are
   preview-only: review, activation and editing still require the latest
   revision. List profiles to see retained versions; set the optional preview
   and comparison revision fields to compare different revisions of the same
   season, or leave them blank for the latest. Existing storage migrates
   lazily, without fabricating older revisions. The library permits up to 100
   historical revisions in addition to its current profile limit; further
   replacement saves are refused rather than silently deleting history.
   Historical records without saved geometry cannot be reconstructed after
   remapping; archive them before saving a replacement. No history deletion
   or export UI is implemented yet. Stable fixture identity migration,
   editable masks, orientation review and calibrated multi-part/3D geometry
   remain incomplete.
4. **Performance and production acceptance.** Renderer tests and deterministic
   frame parity do not qualify 6,000 LEDs under real network load. Audio/visual
   calibration, unavailable-device rehearsals and final creative approval
   remain separate acceptance steps.

Further annual remapping work includes editable masks and stable identities
for replacement fixtures. Production release still requires local testing.

## Developer verification

Run the repository workflows from the root:

```sh
python -m pip install mido==1.3.3 PyYAML==6.0.3 Jinja2==3.1.6
python -W error::DeprecationWarning -m unittest discover -s tests -v
node --test tests/js/*.test.cjs
python tools/build_dashboard_bundle.py --check
node --check custom_components/twinkly_area_state/frontend/twinkly-dashboard.js
python tools/benchmark_symphony.py --verify-preview
```

The optional benchmark uses twelve synthetic 500-LED RGB grids, a shared
piano/countdown fixture and 10% brightness. It measures direct rendering
and separately compares all 3,600 frames with decoded preview bytes. On the
development machine the verification run measured 18.25 ms median and
30.47 ms at the 95th percentile. Three frames exceeded 66.67 ms. These
numbers exclude transport and speaker timing. They cannot establish actual
frame drops, hardware throughput or physical synchronisation.

The Orchestra workflow also installs its audio dependencies and requires the
audio-rendering tests to execute. Edit canonical modules in `examples/`, then
run `python tools/build_dashboard_bundle.py` before committing. Synthetic test
fixtures and mocked services must remain independent of live devices.

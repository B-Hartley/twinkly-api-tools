# Symphony implementation and review status

This page describes the implementation reviewed on 8 December 2026. The full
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

The soundtrack is installed separately under Home Assistant's `www` directory.
See [audible rehearsal](../examples/symphony-audible-rehearsal.md) for the MP3,
URL and Prepare options. The readiness check does not start playback and does
not replace a physical check of speech, countdown, emergency stop and handover.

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
   primary revision. Historical audio files and approved full-power output
   settings are not yet archived.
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

The next feature milestone is explicit release/output-profile approval
and historical audio preservation, followed by further annual remapping improvements. The current maintenance
pass fixes the confirmed bugs before expanding those interfaces.

## Developer verification

Run the repository workflows from the root:

```sh
python -m pip install mido==1.3.3 PyYAML==6.0.3
python -W error::DeprecationWarning -m unittest discover -s tests -v
node --test tests/js/*.test.cjs
python tools/build_dashboard_bundle.py --check
node --check custom_components/twinkly_area_state/frontend/twinkly-dashboard.js
```

The Orchestra workflow also installs its audio dependencies and requires the
audio-rendering tests to execute. Edit canonical modules in `examples/`, then
run `python tools/build_dashboard_bundle.py` before committing. Synthetic test
fixtures and mocked services must remain independent of live devices.

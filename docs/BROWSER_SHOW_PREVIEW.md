# Browser-only Christmas show preview

The read-only authenticated WebSocket command `twinkly_area_state/show_preview`
accepts variant original, house_chase, elf_chase_v3 or countdown. It uses the
same installed JSON plans and timeline compiler as the live show. It returns
archived coordinates, exact pane memberships, static RGB(W) patterns and
spiral geometry, not controller addresses or authentication data. It never
prepares or starts the real show, contacts controllers, calls HA services,
or touches Sonos. Maps are unavailable if virtual groups are not loaded;
clients must label any estimated geometry.

Live House and the Symphony preview/instrument/readiness cards are included in
the integration's [dashboard bundle](../examples/BUNDLED_DASHBOARD_INSTALL.md).
Browser audio should be served by the same HA origin, normally under
`/local/christmas_lights_on/christmas_audio/`. Load the chosen programme and
press the browser audio Play button; no live service is needed.

Symphony uses the separate `twinkly_area_state/symphony_preview` command for
bounded canonical RGB frame chunks from the same Python renderer as live
playback. See [Symphony status](SYMPHONY_STATUS.md) for the current mapping,
timing and rehearsal limitations. Room and car previews are schematic;
live reconstruction shows intended output, not physical feedback.

Stored movie footage remains an approximation. To investigate raw retrieval
on a LAN computer with devices.json, with no show running:

```powershell
python .\probe_movie_frames.py --controller "Office Left" --movie "Eclipse"
```

Use the exact local catalogue name. The probe does not change the selected
movie and only tries current-movie paths when the existing selection matches
the catalogue ID and UUID. All paths after authentication are GET-only.
The result is written privately in ignored api-probes/. A binary matching
descriptor and size is only a candidate, not proof of correct frame order
or identity. A failed probe means no supported readback has been found, not
that a different firmware or app upload capture could never work.

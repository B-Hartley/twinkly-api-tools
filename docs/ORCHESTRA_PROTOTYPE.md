# Orchestra and Symphony development

The initial instrument prototype has grown into shared score rendering,
season profiles, browser rehearsal and limited physical Symphony rehearsal.
See [Symphony implementation and review status](SYMPHONY_STATUS.md) for the
implemented features, remaining design work and developer checks.

## Browser instrument card

The integration includes `orchestra-instrument-card` in its
[bundled dashboard resource](../examples/BUNDLED_DASHBOARD_INSTALL.md).
After registering that resource, add a manual card:

```yaml
type: custom:orchestra-instrument-card
```

Use Load performers to retrieve archived preview geometry. Select a performer
and instrument, set tempo/brightness, and play a phrase. Pause, seek and loop
are browser operations. The card does not call light, car or Sonos services.
The backend returns bounded frame chunks at 15 fps using saved group 2D maps.

This standalone instrument audition can pause while loading a chunk; it is
not the audio-synchronised full Symphony preview. Discovery and offline fallback
can still require the complete Front/V3 archive. General physical auditions,
editable instrument presets and 3D/seasons comparison remain unfinished.

## Full Symphony

Use Symphony in Live House or add `custom:symphony-preview-card` for a full
browser rehearsal and season assignment/review. A browser preview does not
prepare a physical show. Use the separate readiness card and
[audible rehearsal instructions](../examples/symphony-audible-rehearsal.md)
for an intentional, limited physical rehearsal.

# Orchestra prototype (issue #80)

Development branch only. Do not replace the production integration with this
prototype without testing. It does not yet play the Symphony on physical lights.

## Simulator instrument card

Copy examples/orchestra-instrument-card.js to the Home Assistant www directory,
register /local/orchestra-instrument-card.js as a JavaScript module dashboard
resource, and add a manual card:

```yaml
type: custom:orchestra-instrument-card
```

Use Load performers to retrieve the existing archived V3 preview geometry.
Select a performer and instrument, set tempo/brightness, and play a phrase.
Pause, seek and loop are local browser operations. No light, car or Sonos
services are called. The Python backend returns up to 30 frames per request
at 15 fps. Chunk loading can temporarily pause the preview; this is not yet
an audio-synchronised rehearsal. Only valid saved group 2D geometry is used
for auditions. The existing V3 archive footprint may be required for discovery.

The separate card does not replace the private Live House card. Integration
into that card, full-show playback, season selection, live auditions,
persistent presets, 3D rendering and soundtrack production remain pending.

## Development tests

From the repository root:

```sh
python -m unittest discover -s tests -p 'test_orchestra*.py'
node --check examples/orchestra-instrument-card.js
```

These are developer checks, not evidence of physical output timing.

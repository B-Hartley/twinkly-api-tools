# Twinkly with Music Assistant

Experimental local input tested against the Music Assistant 2.11.2 packet encoder.
The [WLED Audio Sync plugin](https://www.music-assistant.io/plugins/wled-audio-sync/)
uses the same Sendspin visualizer pipeline as Hue. No WLED or Hue hardware is required.
It forwards 16 frequency levels, loudness and transient peaks. A peak is not a
downbeat. This path supplies neither BPM nor advance choreography.

## Check reception without touching any lights

1. Install the integration version containing this change and restart Home Assistant.
2. In Music Assistant open **Settings → Plugins → Add a plugin → WLED Audio Sync**.
   Use UDP port **11988**. Keep Balanced response, 6 dB sensitivity and 100 ms timing initially.
3. In the player bar, open the grouping control for a playing Sendspin group.
   Add **WLED Sync (port 11988)**. It is a light, so it won't appear as a standalone
   audio destination. If unavailable, try the Sendspin web player for an isolated
   test. A speaker reporting AirPlay alone does not establish Sendspin grouping.
4. On the Twinkly Area Manager device, enable **Music input**. Inspect its
   `music_signal` attribute after three seconds. It should say `receiving`.
   This switch alone never changes a light. It defaults off after restart.

| Signal | Meaning |
| --- | --- |
| disabled | Socket closed |
| waiting | No valid packets yet |
| receiving | Active signal received within one second |
| silent | Recent packet with zero volume and bands |
| stale | Feed stopped for at least one second |

For waiting or stale, check grouping and that IPv4 multicast 239.0.0.1 on port
11988 reaches the Home Assistant host's default interface. Use a trusted LAN
with one sender. The protocol has no authentication. No audio is stored.

## Try one controller

Start at 10% brightness on a virtual controller, outside any scheduled show.
Avoid reactive lighting around anyone sensitive to flashing. Select either effect
in the Home Assistant light controls.

- **Music gold pulse** responds to bass, loudness and short attacks.
- **Music spectrum** maps low to high frequencies from left to right, using
  height for the levels. Each member uses its own saved coordinates, falling
  back to wire order. Pane-specific selection is not supported.

The effects use the normal group transport, with the full 0–255 brightness range.
Standalone HTTP controllers refresh more slowly. If lights lag, increase Light
timing in Music Assistant. The listener stores the latest features only.
Loss of signal fades to dim amber within a second. Turning the input off also
leaves dim amber. To finish, choose the previous movie or turn the light off,
then disable Music input and remove WLED Sync from the group.

## Conservatory equaliser

With Music spectrum, Conservatory Icicles shows 16 columns from bass on the
left to treble on the right using the saved map. Each fills from the bottom
in green, amber and red. White tips flash on hits. Peak markers hold for 220 ms and then fall.
Each column responds to changes against its own recent average. The tree uses the original
3D heights when available. A single green, amber and red meter fills from
the base with a white leading edge and falls back after each attack. A 340 ms gap between triggers
limits repeated accents. The small present flashes ice blue to treble (bands
12–16), the medium fills mint green to midrange (5–11), and the large pulses
gold to bass (1–4). Without verified present partitions the controller falls
back to a single alternating sweep.
These roles use controller names. Other names retain the original spectrum.

## Front Music spectrum

Select Music spectrum on the Front group. A fresh full-group start clears the
controllers before real-time playback. To reclaim a follower that has reverted
to a movie, turn the Front group off, then start Music spectrum again.

- Bass attacks send gold and violet waves in alternating directions across
  six bushes. The two halves of a tall bush move together.
- Seven lounge and bar panes fill in green to the low mids. The ten office,
  landing and bedroom panes answer in violet across the higher bands. A gold
  highlight follows the window chase route one step per detected hit.
- The light tree fills as a single level meter. The roof icicles pick up
  treble and send staggered blue-white drops down on hits.

The show uses the shared input. Front and Conservatory remain independently
selectable. Music gold pulse and the automatic movie schedule are unchanged.

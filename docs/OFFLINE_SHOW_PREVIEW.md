# Offline Christmas show preview

As of integration version 0.3.50, the browser preview WebSocket command does not require a functioning local controller network. The original virtual-light projection is reused if complete; otherwise a complete archived group is selected by the show target footprint and reconstructed using the existing pane, rainbow, countdown and spiral helpers.

- Works with maintenance mode on or incomplete live discovery, provided the saved group archive is complete.
- The archive must cover the complete Christmas show even when previewing a countdown or individual movie.
- Geometry, wire-order pane partitions and last captured shared movie names come from local storage. No device discovery, authentication, service call, state modification or map upload is performed by this path.
- Invalid, incomplete or ambiguous group archives cause an explicit WebSocket error rather than a successful empty geometry response.
- The response includes mapping_status with the source, mapped LED count, and, for offline data, controller count and estimated pixel widths. Archived movie catalogues are snapshots, not proof that the physical controllers still contain those movies.
- Older group archives may omit pixel width. The offline projection uses archived movie descriptors or matching saved hardware metadata, with an explicitly reported visual-only RGB fallback if unavailable. No physical frame is transmitted.

Upgrade the integration and restart Home Assistant. Existing map archives and the dashboard effect cache should remain untouched. The browser card may need a hard refresh. Leave maintenance mode enabled to test offline operation without controller communication.

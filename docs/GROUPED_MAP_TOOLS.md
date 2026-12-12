# Maintained map and movie tools

Run these tools from the repository root. Existing Home Assistant lighting,
show and recovery documentation remains in [Home Assistant setup](HOME_ASSISTANT.md).

| Task | Entry point |
|---|---|
| Inspect controllers and compare snapshots | `twinkly_inspector.py` |
| Capture, verify, group or ungroup Areas | `area_manager.py` |
| Audit or restore standalone LAN 3D maps | `audit_3d_maps.py` |
| Compare saved, LAN and cloud 3D maps | `audit_3d_maps_full.py` |
| Correct an existing grouped 2D map | `update_grouped_2d_map.py` |
| Diagnose one controller's grouped map | `check_grouped_map_write.py` |
| Diagnose cloud geometry and editor metadata | `diagnose_cloud_area.py` |
| Upload, audit or remove native movies | [Front movie tools](../Front_movies_V3/README.txt) |

## Grouped 2D map corrections

`Front_2D_corrected_v3.zip` is the retained candidate bundle, including original
evidence and the HA reference. The seven extracted files previously in
`map_update/` duplicate this ZIP: five match byte for byte and two differ only
in line endings. Keep the ZIP and your original 3D reference archives private.

The canonical updater combines the paced LAN transport and corrected cloud
payload from the earlier versioned tools. LAN and cloud updates are separate
guarded phases; neither phase rolls back partial changes automatically.

```powershell
python .\update_grouped_2d_map.py --offline
# Read-only preflight of the LAN phase:
python .\update_grouped_2d_map.py --lan-only
# Explicitly confirmed LAN writes, only if required:
python .\update_grouped_2d_map.py --lan-only --execute
# Read-only cloud phase, after every LAN map matches:
python .\update_grouped_2d_map.py
# Explicitly confirmed cloud PUT, without LAN writes:
python .\update_grouped_2d_map.py --execute
```

Both phases require the controllers to be off with empty movie catalogues,
and Home Assistant and app communications stopped. Unknown maps, mismatched
group identity or incomplete reads stop the operation. The LAN phase skips
already-corrected maps and checks geometry immediately before each write.
The cloud phase requires every LAN map to match first.

These correction commands are not routine checks for a group with movies
installed. Use the read-only inspector or diagnostics for that purpose:

```powershell
python .\check_grouped_map_write.py --member "BackR Bush Top"
python .\diagnose_cloud_area.py
# Fully offline check of the bundled target and editor geometry:
python .\diagnose_cloud_area.py --offline
```

The single-controller diagnostic reads its identity, group and map. The cloud
diagnostic reads only cloud data. Neither changes maps, groups, movies or mode.

## Resuming movie uploads

From `Front_movies_V3`:

```powershell
python .\upload_movies.py --verify-files
python .\upload_movies.py --resume
python .\upload_movies.py --resume --execute --workers 3
```

Use `--workers 1 --slow` for conservative pacing. Keep the local upload journal;
verified matching entries are skipped and uncertain writes stop for inspection.
Do not clear a catalogue merely to resume an interrupted upload.

## Preserved evidence and specialist recovery

The historical movie audit and clear reports remain tracked because they are
distinct observations. Existing ignore rules exclude new private reports,
generated mapping evidence and audio. The retained map ZIP is unchanged.

Earlier versioned updaters and the one-off decimal recovery test remain in
[the pre-cleanup archive](https://github.com/B-Hartley/twinkly-api-tools/tree/archive/pre-cleanup-20261127)
at commit `3181eacc1f484e196172094ba1abd39a91aa9657`. The V4 updater's
`--recovery-member`/`--recovery-layout` path and `test_grouped_map_decimal.py`
were designed for one explicitly reviewed scientific-notation coordinate
anomaly. The canonical updater intentionally refuses such unknown layouts.
If that specialist case recurs, inspect the archived implementation and fresh
private evidence before choosing a repair; do not bypass the current guards.

Use a separate checkout when examining archived scripts. Preserve local
controller backups and upload journals when updating the main checkout.

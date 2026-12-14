"""Translate reviewed preview leaves to physical group membership, without I/O."""
import hashlib
import json

from .orchestra_score import Controller, Fixture, Season, PreparedScore
from .symphony_preview import compile_preview
from .orchestra_seasons import fingerprint
from .symphony_revision import require_current_revision

def _compile_physical(ctx, preview):
    leaves={}
    groups={}
    for group in ctx.get("virtual_groups",[]):
        for entity in group.entities:
            member=getattr(entity,"member",None)
            if member is None:
                continue
            mac=member["mac"]
            partitions=group.pane_maps.get(mac,[])
            index=getattr(entity,"index",None)
            if index is None and partitions:
                continue
            if index is not None and not 0<=index<len(partitions):
                continue
            indices=partitions[index] if index is not None else range(member["led_count"])
            key=entity.show_key
            if key in leaves:
                raise ValueError("Ambiguous live fixture: "+key)
            leaves[key]=(mac,tuple(indices),group)
    controllers={}
    fixtures={}
    for key,fixture in preview.season.fixtures.items():
        pixels=[]
        for leaf,index in fixture.pixels:
            if leaf not in leaves:
                raise ValueError("Missing live fixture: "+leaf)
            mac,indices,group=leaves[leaf]
            if len(indices)!=preview.season.controllers[leaf].count:
                raise ValueError("Live pane changed: "+leaf)
            pixels.append((mac,indices[index]))
            groups[id(group)]=group
        fixtures[key]=Fixture(key,tuple(pixels),fixture.points,
                              fingerprint(preview),True)
    for group in groups.values():
        if group.master["role"]=="none":
            raise ValueError("Standalone live controllers are unsupported")
        for member in group.members:
            mac=member["mac"]
            if mac in controllers:
                raise ValueError("Controller occurs in multiple groups")
            controllers[mac]=Controller(member["led_count"],member["width"])
    season=Season("physical",controllers,fixtures,preview.season.roles)
    return PreparedScore(preview.score,season),tuple(groups.values())


def physical_fingerprint(ctx, preview):
    """Hash the full participating wire footprint and ordered fixture pixels locally."""
    prepared, groups = _compile_physical(ctx, preview)
    payload = {
        "mapping": fingerprint(prepared),
        "groups": sorted(
            [sorted((m["mac"], m["role"], m["offset"], m["size"],
                     m["led_count"], m["width"]) for m in group.members)
             for group in groups]
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def compile_live(ctx, geometry, profile):
    if not profile or not profile.get("reviewed"):
        raise ValueError("An explicitly reviewed season is required")
    require_current_revision(profile)
    preview, _ = compile_preview(geometry, profile["roles"])
    if fingerprint(preview) != profile["fingerprint"]:
        raise ValueError("Season geometry changed; review and activate again")
    if not profile.get("physical_fingerprint"):
        raise ValueError("Season lacks physical mapping approval; save and review again")
    if physical_fingerprint(ctx, preview) != profile["physical_fingerprint"]:
        raise ValueError("Physical controller or pane mapping changed; save and review again")
    return _compile_physical(ctx, preview)

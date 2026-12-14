"""Versioned, local HA season profiles. Never contacts physical controllers."""
import asyncio
import hashlib
import json
import re

from homeassistant.helpers.storage import Store
from .symphony_preview import compile_preview, preview_chunk
from .symphony import draft_score
from .symphony_revision import current_revision, revision_status, require_current_revision
from .symphony_history import archived_renderer_status, historical_renderer, has_bundled_audio
from .symphony_output import approval_id, approved_output, validate_output

MAX_HISTORICAL_REVISIONS = 100

def fingerprint(prepared):
    """Changes when selected geometry, LED ordering or role binding changes."""
    season=prepared.season
    payload={
        "roles":dict(season.roles),
        "fixtures":{key:{"points":f.points,"pixels":f.pixels}
                    for key,f in season.fixtures.items()},
        "controllers":{key:(c.count,c.width) for key,c in season.controllers.items()},
    }
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),
                                     allow_nan=False).encode()).hexdigest()

def assess_roles(geometry, bindings):
    """Explain individual assignments before the full score compiler runs."""
    maps, aliases = geometry["maps"], geometry["aliases"]
    requirements = {track.role: track.required for track in draft_score().tracks}
    requirements["countdown"] = False
    rows, owners = [], {}
    for role, required in requirements.items():
        key = bindings.get(role)
        row = {"role": role, "required": required, "fixture": key,
               "status": "missing" if required else "optional_unassigned", "leds": None}
        rows.append(row)
        if not key:
            continue
        leaves = (key,) if key in maps else tuple(aliases.get(key, ()))
        if not leaves or len(leaves) != len(set(leaves)) or any(leaf not in maps for leaf in leaves):
            row["status"] = "fixture_missing"
            continue
        if any(maps[leaf].get("source") != "2d"
               or not maps[leaf].get("points")
               or len(maps[leaf]["points"]) != maps[leaf].get("count") for leaf in leaves):
            row["status"] = "map_missing"
            continue
        row.update(status="mapped", leds=sum(maps[leaf]["count"] for leaf in leaves))
        for leaf in leaves:
            owners.setdefault(leaf, set()).add(key)
    overlaps = set().union(*(keys for keys in owners.values() if len(keys) > 1))
    for row in rows:
        if row["status"] == "mapped" and row["fixture"] in overlaps:
            row["status"] = "overlap"
    return rows


def snapshot_geometry(geometry, roles, points):
    """Retain only selected ordered 2D coordinates and fixture aliases."""
    return {
        "maps": {key: {"source": "2d", "count": len(coords),
                       "points": [list(point) for point in coords]}
                 for key, coords in points.items()},
        "aliases": {key: list(geometry["aliases"][key])
                    for key in set(roles.values()) if key not in points},
    }


def profile_summary(profile):
    """Keep coordinates out of profile listings and ordinary mutation replies."""
    return {**{key: value for key, value in profile.items() if key != "preview_geometry"},
            "archive_available": profile.get("preview_geometry") is not None,
            "bundled_audio": has_bundled_audio(profile),
            "revision_status": revision_status(profile),
            "preview_status": archived_renderer_status(profile)}


def render_archived_preview(profile, start_frame, count, brightness):
    """Render saved maps only, never a substitute current/live layout."""
    status = archived_renderer_status(profile)
    if status == "unavailable":
        require_current_revision(profile)
    compiler, renderer = compile_preview, preview_chunk
    if status == "historical":
        release = historical_renderer(profile)
        compiler, renderer = release.compile_preview, release.preview_chunk
    geometry = profile["preview_geometry"]
    roles = profile["roles"]
    prepared, _ = compiler(geometry, roles)
    if fingerprint(prepared) != profile["fingerprint"]:
        raise ValueError("Archived geometry failed its fingerprint check")
    result = renderer(geometry, roles, start_frame, count, brightness)
    # Keep membership separate from the renderer. The browser can compare
    # assignments and ordered maps using the points it already has.
    result["role_bindings"] = {
        role: {"fixture": key, "leaves": [key] if key in geometry["maps"]
               else geometry["aliases"][key]} for role, key in roles.items()
    }
    result["revision_status"] = revision_status(profile)
    result["preview_status"] = status
    result["fidelity"] = {
        "current": "Saved seasonal 2D geometry; matching pinned score; simulated output",
        "historical": "Saved seasonal 2D geometry; matching bundled historical renderer; simulated output",
        "unpinned": "Saved seasonal 2D geometry; unpinned, using current score; simulated output",
    }[status]
    return result


class SeasonLibrary:
    def __init__(self,hass,entry_id,ctx=None):
        self.ctx=ctx
        self.store=Store(hass,1,"twinkly_area_state.orchestra."+entry_id)
        self.lock=asyncio.Lock()

    @staticmethod
    def validate_name(name):
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",name):
            raise ValueError("Use 1–40 letters, digits, underscores or hyphens")

    async def _load(self):
        return await self.store.async_load() or {"profiles":{},"active":None}

    async def list(self):
        async with self.lock:
            data = await self._load()
            # History contains private coordinates just like current profiles.
            # Expose summaries only, including revision identity and compatibility.
            return {**{key: value for key, value in data.items()
                       if key not in ("profiles", "history")},
                    "profiles": {name: profile_summary(profile)
                                 for name, profile in data["profiles"].items()},
                    "history": {name: [profile_summary(profile) for profile in
                                       sorted(revisions.values(),
                                              key=lambda p: p["revision"], reverse=True)]
                                for name, revisions in data.get("history", {}).items()}}

    async def archived_profile(self, name, revision):
        self.validate_name(name)
        if type(revision) is not int or revision < 1:
            raise ValueError("A positive saved revision number is required")
        async with self.lock:
            data = await self._load()
            profile = data["profiles"].get(name)
            if not profile or profile["revision"] != revision:
                profile = data.get("history", {}).get(name, {}).get(str(revision))
            if not profile or profile["revision"] != revision:
                raise ValueError("Profile changed or revision unavailable; reload the archived preview")
            if profile.get("preview_geometry") is None:
                raise ValueError("No saved geometry; archive the matching season before remapping")
            return profile

    async def archive(self, name, geometry, revision):
        """Backfill an older profile only from its matching loaded mapping."""
        self.validate_name(name)
        async with self.lock:
            data = await self._load()
            profile = data["profiles"].get(name)
            if not profile or profile["revision"] != revision:
                raise ValueError("Profile changed; reload before archiving")
            if profile.get("preview_geometry") is not None:
                return profile_summary(profile)
            prepared, points = compile_preview(geometry, profile["roles"])
            if fingerprint(prepared) != profile["fingerprint"]:
                raise ValueError("Geometry changed; cannot archive the original season")
            self._check_physical(profile, prepared)
            profile["preview_geometry"] = snapshot_geometry(geometry, profile["roles"], points)
            await self.store.async_save(data)
            return profile_summary(profile)

    async def assess(self, name, geometry, revision):
        """Compare a saved season with current loaded maps without editing it."""
        self.validate_name(name)
        async with self.lock:
            data = await self._load()
            profile = data["profiles"].get(name)
            if not profile or profile["revision"] != revision:
                raise ValueError("Profile changed; reload before assessing")
            result = {"name": name, "revision": revision, "active": data["active"] == name,
                      "reviewed": profile["reviewed"], "roles": assess_roles(geometry, profile["roles"]),
                      "revision_status": revision_status(profile),
                      "preview_status": archived_renderer_status(profile),
                      "geometry_matches": None, "physical_matches": None}
            try:
                prepared, _ = compile_preview(geometry, profile["roles"])
                result["geometry_matches"] = fingerprint(prepared) == profile["fingerprint"]
                result["mapped_leds"] = sum(c.count for c in prepared.season.controllers.values())
                physical = self._physical(prepared)
                result["physical_matches"] = bool(profile.get("physical_fingerprint")
                                                  and physical == profile["physical_fingerprint"])
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                return {**result, "status": "blocked", "message": str(exc)}
            if not result["geometry_matches"] or not result["physical_matches"]:
                return {**result, "status": "changed",
                        "message": "Mapping differs; save and review a new draft"}
            if result["revision_status"] != "current":
                return {**result, "status": "changed",
                        "message": "Show revision changed or is unpinned; save and review a new draft"}
            if not profile["reviewed"]:
                return {**result, "status": "needs_review",
                        "message": "Mapping matches the draft; confirm visual review"}
            try:
                result["output_profile"] = approved_output(name, profile)
            except ValueError as exc:
                return {**result, "status": "blocked", "message": str(exc)}
            return {**result, "status": "matches_reviewed",
                    "message": "Saved mapping matches; physical orientation still needs observation"}

    async def save(self,name,roles,geometry,expected_revision=None,output_profile=None):
        self.validate_name(name)
        if output_profile is not None:
            output_profile = validate_output(output_profile)
        prepared,points=compile_preview(geometry,roles)
        digest=fingerprint(prepared)
        snapshot=snapshot_geometry(geometry,roles,points)
        physical=self._physical(prepared)
        async with self.lock:
            data=await self._load()
            old=data["profiles"].get(name)
            revision=old["revision"] if old else None
            if revision!=expected_revision:
                raise ValueError("Profile changed; reload before saving")
            if old is None and len(data["profiles"])>=50:
                raise ValueError("Profile limit reached")
            profile={"roles":dict(roles),"fingerprint":digest,
                     "physical_fingerprint":physical,
                     "revision":(revision or 0)+1,"reviewed":False,
                     "show_revision": current_revision(),
                     "preview_geometry":snapshot}
            if output_profile is not None:
                profile["output_profile"] = output_profile
            if old is not None:
                history = data.setdefault("history", {})
                if sum(len(revisions) for revisions in history.values()) >= MAX_HISTORICAL_REVISIONS:
                    raise ValueError("Season revision history limit reached; no saved revision was removed")
                revisions = history.setdefault(name, {})
                if str(revision) in revisions:
                    raise ValueError("Season revision already archived; restore consistent storage before saving")
                # Preserve the exact previous record, including unpinned legacy
                # revisions and any review approval, in the same storage write.
                revisions[str(revision)] = old
            data["profiles"][name]=profile
            if data["active"]==name:
                data["active"]=None
            await self.store.async_save(data)
            return profile_summary(profile)

    def _physical(self,prepared):
        if self.ctx is None:
            return None
        from .orchestra_live import physical_fingerprint
        return physical_fingerprint(self.ctx,prepared)

    def _check_physical(self,profile,prepared):
        if not profile.get("physical_fingerprint") or self._physical(prepared)!=profile["physical_fingerprint"]:
            raise ValueError("Physical mapping changed or is missing; save a new draft")

    async def review(self,name,geometry,revision,output_profile=None):
        """Explicit confirmation of the displayed geometry; no hardware assertion."""
        async with self.lock:
            data=await self._load()
            profile=data["profiles"].get(name)
            if not profile or profile["revision"]!=revision:
                raise ValueError("Profile changed; reload before reviewing")
            require_current_revision(profile)
            prepared,_=compile_preview(geometry,profile["roles"])
            if fingerprint(prepared)!=profile["fingerprint"]:
                raise ValueError("Geometry changed; save a new draft before reviewing")
            self._check_physical(profile,prepared)
            if output_profile is not None:
                output_profile = validate_output(output_profile)
            if output_profile != profile.get("output_profile"):
                raise ValueError("Confirm the exact saved rehearsal settings before review")
            if output_profile is not None:
                profile["output_approval"] = approval_id(name, profile)
            profile["reviewed"]=True
            await self.store.async_save(data)
            return profile_summary(profile)

    async def activate(self,name,geometry,revision):
        async with self.lock:
            data=await self._load()
            profile=data["profiles"].get(name)
            if not profile or profile["revision"]!=revision or not profile["reviewed"]:
                raise ValueError("Review current profile before activation")
            require_current_revision(profile)
            approved_output(name, profile)
            prepared,_=compile_preview(geometry,profile["roles"])
            if fingerprint(prepared)!=profile["fingerprint"]:
                raise ValueError("Geometry changed; review a new draft")
            self._check_physical(profile,prepared)
            data["active"]=name
            await self.store.async_save(data)
            return profile_summary(profile)

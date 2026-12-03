"""Versioned, local HA season profiles. Never contacts physical controllers."""
import asyncio
import hashlib
import json
import re

from homeassistant.helpers.storage import Store
from .symphony_preview import compile_preview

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
            return await self._load()

    async def save(self,name,roles,geometry,expected_revision=None):
        self.validate_name(name)
        prepared,_=compile_preview(geometry,roles)
        digest=fingerprint(prepared)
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
                     "revision":(revision or 0)+1,"reviewed":False}
            data["profiles"][name]=profile
            if data["active"]==name:
                data["active"]=None
            await self.store.async_save(data)
            return profile

    def _physical(self,prepared):
        if self.ctx is None:
            return None
        from .orchestra_live import physical_fingerprint
        return physical_fingerprint(self.ctx,prepared)

    def _check_physical(self,profile,prepared):
        if not profile.get("physical_fingerprint") or self._physical(prepared)!=profile["physical_fingerprint"]:
            raise ValueError("Physical mapping changed or is missing; save a new draft")

    async def review(self,name,geometry,revision):
        """Explicit confirmation of the displayed geometry; no hardware assertion."""
        async with self.lock:
            data=await self._load()
            profile=data["profiles"].get(name)
            if not profile or profile["revision"]!=revision:
                raise ValueError("Profile changed; reload before reviewing")
            prepared,_=compile_preview(geometry,profile["roles"])
            if fingerprint(prepared)!=profile["fingerprint"]:
                raise ValueError("Geometry changed; save a new draft before reviewing")
            self._check_physical(profile,prepared)
            profile["reviewed"]=True
            await self.store.async_save(data)
            return profile

    async def activate(self,name,geometry,revision):
        async with self.lock:
            data=await self._load()
            profile=data["profiles"].get(name)
            if not profile or profile["revision"]!=revision or not profile["reviewed"]:
                raise ValueError("Review current profile before activation")
            prepared,_=compile_preview(geometry,profile["roles"])
            if fingerprint(prepared)!=profile["fingerprint"]:
                raise ValueError("Geometry changed; review a new draft")
            self._check_physical(profile,prepared)
            data["active"]=name
            await self.store.async_save(data)
            return profile

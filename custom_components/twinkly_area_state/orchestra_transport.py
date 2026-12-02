"""Transport adapter for a prepared score, separate from legacy show playback.

The caller must acquire exclusive group ownership through the show lifecycle
before invoking this adapter. It never changes device modes or starts a show.
Only grouped UDP controllers are supported in this initial adapter.
"""
import asyncio
import time
from .orchestra import frame_index

class OrchestraTransport:
    def __init__(self, groups, prepared, owns):
        self.groups=tuple(groups)
        self.prepared=prepared
        self.owns=owns
        self.members={}
        for group in self.groups:
            if group.master["role"]=="none":
                raise ValueError("Standalone controllers are not supported")
            for member in group.members:
                key=member["mac"]
                if key in self.members:
                    raise ValueError("Duplicate controller")
                self.members[key]=member
        if set(self.members)!=set(prepared.season.controllers):
            raise ValueError("Prepared controller footprint differs from live group")
        for key,member in self.members.items():
            controller=prepared.season.controllers[key]
            if controller.count!=member["led_count"] or controller.width!=member["width"]:
                raise ValueError("Controller geometry or wire format changed")
        self.sent=0
        self.skipped=0

    def check(self):
        for group in self.groups:
            if not self.owns(group) or not group.active or group.native_effect:
                raise RuntimeError("Orchestral transport lost exclusive ownership")
            group.guard()
            if any(group.expiry.get(m["mac"],0)<=time.monotonic() for m in group.members):
                raise RuntimeError("Controller authentication expired")

    async def send(self, frames):
        if set(frames)!=set(self.members):
            raise ValueError("Incomplete frame footprint")
        for key,frame in frames.items():
            m=self.members[key]
            if not isinstance(frame,bytes) or len(frame)!=m["led_count"]*m["width"]:
                raise ValueError("Invalid wire frame")
        self.check()
        results=await asyncio.gather(*(g.send_waves([(m,frames[m["mac"]]) for m in g.members])
                                       for g in self.groups),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException):
                raise result
        self.sent+=1

    async def play(self, clock_ms, brightness=1.0):
        """Use caller's audio clock; skip stale frames and never rewind.

        The caller owns cancellation, group locks, authentication and cleanup.
        No retry is made after a transport failure.
        """
        last=-1
        while True:
            self.check()
            elapsed=clock_ms()
            if elapsed>=self.prepared.score.duration_ms:
                return
            if elapsed<0:
                await asyncio.sleep(0.01)
                continue
            index=frame_index(int(elapsed))
            if index<=last:
                await asyncio.sleep(0.01)
                continue
            frames=await asyncio.to_thread(self.prepared.render_frame,index,15,brightness)
            current=clock_ms()
            if current>=self.prepared.score.duration_ms:
                return
            if frame_index(max(0,int(current)))>index+1:
                await asyncio.sleep(0)
                continue
            self.skipped+=max(0,index-last-1)
            await self.send(frames)
            last=index

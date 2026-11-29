#!/usr/bin/env python3
"""Opt-in, one-controller, read-only stored movie download investigation.

Only authentication uses POST. No mode, selection, group, upload or delete
calls are made. Undocumented GET paths are hypotheses, not supported APIs.
"""
import argparse
import datetime
import hashlib
import http.client
import json
from pathlib import Path

from twinkly_inspector import get_devices

LIMIT = 64 * 1024 * 1024


def request_bytes(ip, path, *, token=None, payload=None, limit=1024*1024, timeout=5):
    # Direct connection: no proxies or redirects, bounded response, no retries.
    conn = http.client.HTTPConnection(ip, timeout=timeout)
    headers = {"Accept": "*/*"}
    if token:
        headers["X-Auth-Token"] = token
    if payload is not None:
        headers["Content-Type"] = "application/json"
    try:
        conn.request("POST" if payload is not None else "GET", path,
                     body=json.dumps(payload) if payload is not None else None, headers=headers)
        res = conn.getresponse()
        kind = res.getheader("Content-Type", "").split(";")[0].strip().lower()
        if res.status != 200:
            return res.status, kind, b""
        data = res.read(limit+1)
        if len(data)>limit:
            raise ValueError("Response exceeded safety bound")
        return res.status, kind, data
    finally:
        conn.close()


def auth(ip, timeout):
    import base64
    import os
    challenge = base64.b64encode(os.urandom(32)).decode("ascii")
    status, _, raw = request_bytes(ip, "/xled/v1/login", payload={"challenge": challenge}, timeout=timeout)
    if status != 200:
        raise ValueError("Authentication failed")
    reply = json.loads(raw)
    token = reply["authentication_token"]
    status, _, raw = request_bytes(ip, "/xled/v1/verify", token=token,
                          payload={"challenge-response": reply["challenge-response"]}, timeout=timeout)
    if status != 200 or json.loads(raw).get("code") != 1000:
        raise ValueError("Authentication verification failed")
    return token


def metadata_size(movie):
    count, frames = movie.get("leds_per_frame"), movie.get("frames_number")
    width = {"rgb_raw": 3, "rgbw_raw": 4}.get(movie.get("descriptor_type"))
    if type(count) is not int or type(frames) is not int or not width or count<=0 or frames<=0:
        raise ValueError("Unknown movie frame format")
    expected = count*frames*width
    if expected>LIMIT:
        raise ValueError("Movie exceeds 64 MiB probe limit")
    return expected


def paths(movie, current):
    ident = movie["id"]
    if type(ident) is not int or not 0<=ident<=255:
        raise ValueError("Invalid catalogue ID")
    yield f"/xled/v1/movies/{ident}/full"
    yield f"/xled/v1/movies/full/{ident}"
    yield f"/xled/v1/movies/full?id={ident}"
    if current.get("id")==ident and current.get("unique_id")==movie.get("unique_id") and movie.get("unique_id"):
        yield "/xled/v1/led/movie/full"
        yield "/xled/v1/movies/full"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config")
    p.add_argument("--controller", required=True, help="Exact configured controller name")
    p.add_argument("--movie", required=True, help="Exact local movie name")
    p.add_argument("--timeout", type=float, default=5)
    a = p.parse_args()
    if not 0<a.timeout<=15:
        p.error("Timeout must be between 0 and 15 seconds")
    devices = [d for d in get_devices(argparse.Namespace(ips=None, config=a.config))
               if d["name"].casefold()==a.controller.casefold()]
    if len(devices)!=1:
        p.error("Select exactly one configured controller")
    ip=devices[0]["ip"]
    token=auth(ip,a.timeout)
    def get(path):
        status, _, raw=request_bytes(ip,path,token=token,timeout=a.timeout)
        if status!=200:
            return {}
        result=json.loads(raw)
        return result if result.get("code")==1000 else {}
    catalogue=get("/xled/v1/movies")
    matches=[m for m in catalogue.get("movies",[]) if m.get("name","").casefold()==a.movie.casefold()]
    if len(matches)!=1:
        p.error("Movie not uniquely identified in local catalogue")
    movie=matches[0]
    expected=metadata_size(movie)
    current=get("/xled/v1/led/movies/current")
    root=Path("api-probes")/("movie-"+datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    root.mkdir(parents=True,exist_ok=False)
    report={"controller":devices[0]["name"],"movie":movie,"expected_bytes":expected,"probes":[]}
    try:
        for path in paths(movie,current):
            row={"path":path}
            report["probes"].append(row)
            try:
                status,kind,raw=request_bytes(ip,path,token=token,limit=expected,timeout=a.timeout)
                row.update(status=status,content_type=kind,bytes=len(raw))
                # Require a binary media type as well as exact size. A positive
                # result is still a candidate, pending independent visual verification.
                if status==200 and kind=="application/octet-stream" and len(raw)==expected:
                    # Refuse apparent JSON errors padded or otherwise coincidentally sized.
                    try:
                        json.loads(raw)
                    except (ValueError,UnicodeError):
                        pass
                    else:
                        row["error"]="JSON rather than raw frames"
                        continue
                    (root/"candidate.rgbw" if movie["descriptor_type"]=="rgbw_raw" else root/"candidate.rgb").write_bytes(raw)
                    row["sha256"]=hashlib.sha256(raw).hexdigest()
                    report["result"]="candidate_requires_visual_verification"
                    break
            except (OSError,ValueError,http.client.HTTPException) as exc:
                row["error"]=type(exc).__name__
                # Transport failures could indicate an overloaded controller.
                break
        else:
            report["result"]="no_candidate"
        report.setdefault("result","stopped_on_error")
    finally:
        (root/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(report["result"], root/"report.json")
    return 0 if report["result"]=="candidate_requires_visual_verification" else 2


if __name__=="__main__":
    raise SystemExit(main())

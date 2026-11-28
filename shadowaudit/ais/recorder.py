"""Record live AIS for an area from aisstream.io (free key, set AISSTREAM_API_KEY).

    python -m shadowaudit.ais.recorder                 # run until stopped
    python -m shadowaudit.ais.recorder --minutes 5     # short test run

Writes to data/ais/<area>/ (fixes-YYYYMMDD.csv, vessels.csv) and keeps a status.json with counters.
Reconnects with back-off when the stream drops or goes quiet.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import websockets

from ..aoi import AREAS
from .store import Vessel, append_fixes, read_vessels, write_vessels

URL = "wss://stream.aisstream.io/v0/stream"
ROOT = Path(__file__).resolve().parents[2]


def _key() -> str:
    key = os.environ.get("AISSTREAM_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("AISSTREAM_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        raise SystemExit("set AISSTREAM_API_KEY (environment or .env)")
    return key


def _ship_type(code) -> str:
    try:
        c = int(code)
    except (TypeError, ValueError):
        return ""
    return {3: "special", 5: "special", 6: "passenger", 7: "cargo", 8: "tanker"}.get(c // 10, "other")


class Recorder:
    def __init__(self, area, folder: Path):
        self.area, self.folder = area, folder
        self.vessels = read_vessels(folder)
        self.buffer: list[dict] = []
        self.status = {"started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "positions": 0, "statics": 0, "reconnects": 0, "last_message": None}

    def handle(self, msg: dict) -> None:
        kind, meta = msg.get("MessageType"), msg.get("MetaData", {})
        body = msg.get("Message", {}).get(kind, {})
        mmsi = int(meta.get("MMSI") or body.get("UserID") or 0)
        if not mmsi:
            return
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        self.status["last_message"] = now
        if kind in ("PositionReport", "StandardClassBPositionReport"):
            lat, lon = body.get("Latitude"), body.get("Longitude")
            if lat is None or abs(lat) > 90 or abs(lon) > 180:
                return
            sog = body.get("Sog")
            cog = body.get("Cog")
            self.buffer.append({"t": now, "mmsi": mmsi, "lat": round(lat, 6), "lon": round(lon, 6),
                                "sog_kn": "" if sog is None or sog >= 102.3 else sog,
                                "cog_deg": "" if cog is None or cog >= 360 else cog})
            self.status["positions"] += 1
        elif kind == "ShipStaticData":
            d = body.get("Dimension") or {}
            v = self.vessels.get(mmsi, Vessel(mmsi))
            v.imo = str(body.get("ImoNumber") or v.imo or "")
            if v.imo == "0":
                v.imo = ""
            v.name = (body.get("Name") or v.name or "").strip()
            v.ship_type = _ship_type(body.get("Type")) or v.ship_type
            length = (d.get("A") or 0) + (d.get("B") or 0)
            v.length_m = float(length) if length else v.length_m
            self.vessels[mmsi] = v
            self.status["statics"] += 1

    def flush(self) -> None:
        if self.buffer:
            append_fixes(self.folder, self.buffer)
            self.buffer = []
        write_vessels(self.folder, self.vessels)
        (self.folder / "status.json").write_text(json.dumps(self.status, indent=1))

    async def run(self, key: str, stop_at: float | None) -> None:
        w, s, e, n = self.area.lonlat_box
        sub = {"APIKey": key, "BoundingBoxes": [[[s, w], [n, e]]],
               "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ShipStaticData"]}
        backoff = 5
        while stop_at is None or time.time() < stop_at:
            try:
                async with websockets.connect(URL, ping_interval=30) as ws:
                    await ws.send(json.dumps(sub))
                    backoff, last_flush = 5, time.time()
                    while stop_at is None or time.time() < stop_at:
                        raw = await asyncio.wait_for(ws.recv(), timeout=120)
                        self.handle(json.loads(raw))
                        if time.time() - last_flush > 30:
                            self.flush()
                            last_flush = time.time()
            except (asyncio.TimeoutError, websockets.WebSocketException, OSError) as exc:
                self.status["reconnects"] += 1
                print(f"stream dropped ({exc.__class__.__name__}); retrying in {backoff}s", flush=True)
                self.flush()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 300)
        self.flush()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--minutes", type=float)
    a = p.parse_args(argv)
    area = AREAS[a.area]
    rec = Recorder(area, ROOT / "data" / "ais" / area.key)
    stop_at = time.time() + a.minutes * 60 if a.minutes else None
    try:
        asyncio.run(rec.run(_key(), stop_at))
    except KeyboardInterrupt:
        rec.flush()
    print(json.dumps(rec.status, indent=1))


if __name__ == "__main__":
    main()

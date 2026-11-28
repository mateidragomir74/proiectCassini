"""Offline tests for the GFW client: fixtures only, no network, no real token."""
import json
from pathlib import Path

import pytest

from shadowaudit.ais import imo as imo_mod
from shadowaudit.risk import gfw
from shadowaudit.risk.gfw import GFW, GFWError, MissingToken

FIX = Path(__file__).parent / "fixtures" / "gfw"
TOKEN = "SECRET-TOKEN-abc123"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params), headers))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def client(tmp_path, session, sleeps=None):
    sl = [] if sleeps is None else sleeps
    return GFW(TOKEN, cache_dir=tmp_path / "c", session=session, sleep=sl.append,
               env_file=tmp_path / "none")


def test_fixture_imos_are_synthetic():
    assert imo_mod.synthetic(1) == "9000016" and imo_mod.synthetic(2) == "9000028"
    assert not imo_mod.is_valid("9000016")


def test_parse_identities_multi_and_filter():
    data = load("search_multi_identity.json")
    ids = gfw.parse_identities(data, imo="9000016")
    assert [i.vessel_id for i in ids] == ["synth-vessel-0001-a", "synth-vessel-0001-b"]
    assert ids[0].first_seen.tzinfo is not None and ids[0].last_seen.minute == 30
    assert {i.imo for i in ids} == {"9000016"}
    assert len(gfw.parse_identities(data)) == 3  # unfiltered keeps the lookalike


def test_parse_gap_and_fallbacks():
    a, b = gfw.parse_events(load("events_gap.json"))
    assert a.kind == "gap" and a.intentional is True and a.duration_h == 40.0
    assert a.distance_from_shore_km == 310.2 and a.lat == 10.5 and a.vessel_id == "synth-vessel-0001-b"
    assert b.intentional is None and b.duration_h == 18.0 and b.distance_from_shore_km is None


def test_parse_loitering_port_encounter():
    lo = gfw.parse_events(load("events_loitering.json"))[0]
    assert lo.duration_h == 9.5 and lo.detail["totalDistanceKm"] == 14.2 and lo.intentional is None
    pv = gfw.parse_events(load("events_port_visit.json"))[0]
    assert (pv.port_flag, pv.port_name, pv.port_id) == ("ESP", "VIGO", "esp-vigo")
    assert pv.duration_h == 304.1 and pv.encounter_type is None
    en = gfw.parse_events(load("events_encounter.json"))[0]
    assert en.encounter_type == "carrier-fishing" and en.duration_h == 5.0
    assert en.detail["vessel"]["type"] == "fishing" and en.port_flag is None


def test_search_imo_request_and_filter(tmp_path):
    s = FakeSession(Resp(200, load("search_multi_identity.json")))
    c = client(tmp_path, s)
    ids = c.search_imo("9000016 ")
    assert len(ids) == 2 and c.requests_made == 1
    url, params, headers = s.calls[0]
    assert url.endswith("/v3/vessels/search") and params["where"] == 'imo="9000016"'
    assert params["datasets[0]"] == "public-global-vessel-identity:latest"
    assert headers["Authorization"] == f"Bearer {TOKEN}"


def test_pagination_two_pages(tmp_path):
    s = FakeSession(Resp(200, load("events_port_visit.json")),
                    Resp(200, load("events_port_visit_page2.json")))
    c = client(tmp_path, s)
    ev = c.events(["synth-vessel-0001-b"], "2024-01-01", "2024-12-31", kinds=("port_visit",))
    assert [e.id for e in ev] == ["synth-pv-1", "synth-pv-2"]
    assert [call[1]["offset"] for call in s.calls] == ["0", "1"]
    assert s.calls[0][1]["start-date"] == "2024-01-01"
    assert s.calls[0][1]["datasets[0]"] == "public-global-port-visits-events:latest"


def test_vessel_ids_are_chunked(tmp_path):
    s = FakeSession(Resp(200, {"entries": [], "nextOffset": None}))
    c = client(tmp_path, s)
    c.events([f"v{i}" for i in range(45)], "2024-01-01", "2024-02-01", kinds=("gap",))
    assert len(s.calls) == 3
    assert sum(1 for k in s.calls[0][1] if k.startswith("vessels[")) == 20


def test_cache_hit_no_session_call(tmp_path):
    s = FakeSession(Resp(200, load("events_gap.json")))
    c = client(tmp_path, s)
    c.events(["v"], "2024-01-01", "2024-02-01", kinds=("gap",))
    assert len(s.calls) == 1
    c2 = client(tmp_path, FakeSession(Resp(500)))
    again = c2.events(["v"], "2024-01-01", "2024-02-01", kinds=("gap",))
    assert len(again) == 2 and c2.session.calls == [] and c2.requests_made == 0 and c2.cache_hits == 1


def test_retry_429_then_ok(tmp_path):
    sleeps = []
    s = FakeSession(Resp(429, headers={"Retry-After": "3"}), Resp(200, load("events_gap.json")))
    c = client(tmp_path, s, sleeps)
    assert len(c.events(["v"], "2024-01-01", "2024-02-01", kinds=("gap",))) == 2
    assert c.requests_made == 2 and sleeps == [3.0]


def test_five_429_raise(tmp_path):
    sleeps = []
    s = FakeSession(Resp(429))
    c = client(tmp_path, s, sleeps)
    with pytest.raises(GFWError) as ei:
        c.search_imo("9000016")
    assert len(s.calls) == 5 and len(sleeps) == 4 and TOKEN not in str(ei.value)


def test_5xx_retried_and_4xx_not(tmp_path):
    s = FakeSession(Resp(503), Resp(200, {"entries": []}))
    assert client(tmp_path, s).search_imo("9000016") == []
    s = FakeSession(Resp(400))
    with pytest.raises(GFWError):
        client(tmp_path / "x", s).search_imo("9000016")
    assert len(s.calls) == 1


def test_missing_token(tmp_path, monkeypatch):
    monkeypatch.delenv("GFW_API_TOKEN", raising=False)
    s = FakeSession(Resp(200, {}))
    c = GFW(cache_dir=tmp_path / "c", session=s, sleep=lambda x: None, env_file=tmp_path / "nope")
    with pytest.raises(MissingToken) as ei:
        c.search_imo("9000016")
    assert "globalfishingwatch.org/our-apis/tokens" in str(ei.value) and s.calls == []


def test_token_from_env_file_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv("GFW_API_TOKEN", raising=False)
    f = tmp_path / ".env.local"
    f.write_text(f"# c\nOTHER=1\nGFW_API_TOKEN='{TOKEN}'\n", encoding="utf-8")
    assert gfw.load_token(f) == TOKEN
    monkeypatch.setenv("GFW_API_TOKEN", "from-env")
    assert gfw.load_token(f) == "from-env"


def test_token_never_leaks(tmp_path):
    s = FakeSession(Resp(401))
    c = client(tmp_path, s)
    with pytest.raises(GFWError) as ei:
        c.search_imo("9000016")
    assert TOKEN not in str(ei.value) and TOKEN not in repr(c) and TOKEN not in str(c)
    s2 = FakeSession(Resp(200, load("events_gap.json")))
    c2 = client(tmp_path / "ok", s2)
    c2.events(["v"], "2024-01-01", "2024-02-01", kinds=("gap",))
    files = list((tmp_path / "ok" / "c").iterdir())
    assert files and all(TOKEN not in p.read_text(encoding="utf-8") for p in files)
    assert all(TOKEN not in p.name for p in files)


def test_attribution_and_docstring():
    assert gfw.ATTRIBUTION == "Powered by Global Fishing Watch"
    assert "CC BY-NC 4.0" in gfw.__doc__

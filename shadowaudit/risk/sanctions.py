"""EU vessel sanctions list: Annex XLII of Council Regulation (EU) No 833/2014 (Article 3s).

Builds, from the primary legal texts, every vessel the EU ever listed under Article 3s, with
the date its listing applied. Used as the label set for a model that may only look at behaviour
from BEFORE a vessel's listing, so every date here is traceable to one act.

Source: the Publications Office CELLAR repository (same documents as EUR-Lex). EUR-Lex HTML pages
answer scripts with an AWS WAF challenge (HTTP 202); CELLAR returns the act as XHTML:

    GET http://publications.europa.eu/resource/celex/<CELEX>   (-L)
    Accept: application/xhtml+xml, Accept-Language: eng

Table markup (both amending acts and the consolidated text): rows of five <td>
    number ("1."), vessel name, IMO (7 digits), grounds ("Article 3s(2), point (a): ..."),
    date of application (d.m.yyyy)
Amending acts wrap the inserted text in quotes (‘606. ... 24.4.2026’;). Deleted entries appear
only in prose ("entries 175, 176 and 177 are deleted").

`listed_on` is the annex's own "Date of application" column. `oj_date` is the publication date
of the act in the Official Journal (from the act's header), stored separately.

CLI:
    python -m shadowaudit.risk.sanctions [--seed-from DIR] [--discover] [--offline]
writes data/sanctions/eu_vessels.csv and prints a reconciliation table. Exit code 1 if the
reconstructed current list differs from the consolidated annex.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from shadowaudit.ais import imo as imo_mod

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "cache" / "eurlex"
OUT_CSV = ROOT / "data" / "sanctions" / "eu_vessels.csv"

CELLAR = "http://publications.europa.eu/resource/celex/{celex}"
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
HEADERS = {
    "Accept": "application/xhtml+xml",
    "Accept-Language": "eng",
    "User-Agent": "research-script/0.1",
}
PAUSE_S = 1.0

# Acts that touch Annex XLII, in order. Kind and counts are measured from the texts, not set here.
ACTS: list[tuple[str, str]] = [
    ("32024R1745", "14th"),
    ("32024R3192", "15th"),
    ("32025R0395", "16th"),
    ("32025R0932", "17th"),
    ("32025R1494", "18th"),
    ("32025R2033", "19th"),
    ("32025R2618", "unnumbered (Dec 2025)"),
    ("32026R0506", "20th"),
    ("32026R1848", "21st"),
]
# Later amendments of 833/2014 checked to contain no Annex XLII change.
CHECKED_NO_ANNEX = ["32024R2465", "32024R2761", "32026R0124", "32026R1805", "32026R2632"]
CONSOLIDATED_BASE = "02014R0833"
CONSOLIDATED_LATEST = "02014R0833-20260724"
# Consolidated versions (listed via SPARQL on 2026-11-28) checked against the state after each act.
CONSOLIDATED_CHECKS = [f"02014R0833-{d}" for d in (
    "20240625", "20241217", "20250225", "20250521", "20250720", "20251024", "20251219", "20260424")]

CSV_COLUMNS = [
    "imo", "name", "other_names", "package", "listed_on", "oj_date", "act", "celex",
    "grounds_point", "delisted_on", "delisted_by", "imo_valid", "source_url",
]

_WS = re.compile(r"[\s ]+")
_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
_QUOTES = "‘’'\"“”"


# --------------------------------------------------------------------------- fetching
def fetch(celex: str, cache_dir: Path = CACHE_DIR, session=None, offline: bool = False) -> str:
    """Return the XHTML of a CELEX document, from the disk cache or from CELLAR (one request)."""
    cache_dir = Path(cache_dir)
    path = cache_dir / f"{celex}.html"
    if path.exists():
        return path.read_text(encoding="utf-8")
    if offline:
        raise FileNotFoundError(f"{path} not cached and --offline given")
    import requests

    _pause()
    s = session or requests
    r = s.get(CELLAR.format(celex=celex), headers=HEADERS, timeout=120, allow_redirects=True)
    if r.status_code != 200 or "<html" not in r.text[:2000].lower():
        raise RuntimeError(f"CELLAR {celex}: HTTP {r.status_code}, {r.headers.get('content-type')}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(r.text, encoding="utf-8")
    return r.text


_last_call = [0.0]


def _pause() -> None:
    wait = PAUSE_S - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def sparql(query: str) -> list[dict]:
    """Run one SPARQL query against the Publications Office endpoint, return CSV rows."""
    import io

    import requests

    _pause()
    r = requests.get(SPARQL, params={"query": query}, timeout=120,
                     headers={"Accept": "text/csv", "User-Agent": HEADERS["User-Agent"]})
    r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.text)))


def seed_cache(src: Path, cache_dir: Path = CACHE_DIR) -> list[str]:
    """Copy already-downloaded CELEX .html files into the cache (read as data, never executed)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for p in sorted(Path(src).glob("*.html")):
        if re.fullmatch(r"[0-9]{5}R[0-9]{4}(-[0-9]{8})?", p.stem):
            dst = cache_dir / p.name
            if not dst.exists():
                shutil.copyfile(p, dst)
                copied.append(p.name)
    return copied


# --------------------------------------------------------------------------- parsing
@dataclass
class Row:
    number: int
    name: str
    imo: str
    grounds_point: str
    grounds_text: str
    applies_from: dt.date
    mode: str = "annex"  # annex (full annex text) | add | replace | delete


class _Stream(HTMLParser):
    """Turns XHTML into an ordered stream of ("text", str) blocks and ("row", [cell, ...]) rows.

    Text goes to the innermost open cell; a row holds only its own direct cells, so a vessel
    table nested in a "(2) the following entries are added:" list item comes out clean.
    """

    BLOCK = {"p", "div", "br", "td", "tr", "table", "h1", "h2", "h3", "li", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.events: list[tuple[str, object]] = []
        self.tables: list[dict] = []  # each: {"row": list|None, "cell": list|None}
        self.buf: list[str] = []

    def _flush(self) -> None:
        text = _WS.sub(" ", "".join(self.buf)).strip()
        self.buf = []
        if text:
            self.events.append(("text", text))

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self._flush()
        if tag == "table":
            self.tables.append({"row": None, "cell": None})
        elif not self.tables:
            return
        elif tag == "tr":
            self._end_row()
            self.tables[-1]["row"] = []
        elif tag == "td" or tag == "th":
            t = self.tables[-1]
            self._end_cell()
            if t["row"] is None:
                t["row"] = []
            t["cell"] = []
        elif tag == "br" and self.tables[-1]["cell"] is not None:
            self.tables[-1]["cell"].append("\n")
        elif tag == "p" and self.tables[-1]["cell"] is not None:
            self.tables[-1]["cell"].append("\n")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self._flush()
        if not self.tables:
            return
        if tag in ("td", "th"):
            self._end_cell()
        elif tag == "tr":
            self._end_row()
        elif tag == "table":
            self._end_row()
            self.tables.pop()

    def handle_data(self, data):
        self.buf.append(data)
        if self.tables and self.tables[-1]["cell"] is not None:
            self.tables[-1]["cell"].append(data)

    def _end_cell(self):
        t = self.tables[-1]
        if t["cell"] is not None:
            lines = [_WS.sub(" ", x).strip() for x in "".join(t["cell"]).split("\n")]
            t["row"].append("\n".join(x for x in lines if x))
            t["cell"] = None

    def _end_row(self):
        t = self.tables[-1]
        self._end_cell()
        if t["row"]:
            self.events.append(("row", t["row"]))
        t["row"] = None


def _events(html: str) -> list[tuple[str, object]]:
    p = _Stream()
    p.feed(html)
    p.close()
    p._flush()
    return p.events


def parse_date(s: str) -> dt.date:
    m = _DATE.search(s)
    if not m:
        raise ValueError(f"no d.m.yyyy date in {s!r}")
    d, mth, y = map(int, m.groups())
    return dt.date(y, mth, d)


_CITE = re.compile(r"Article 3s(?:\(2\))?,?\s*(?:paragraph 2\s*(?:\(2\))?,?\s*)?(?:points?\s*)?"
                   r"((?:\([a-z]{1,2}\)(?:\s*(?:,|and)\s*)?)+)")


def grounds_point(text: str) -> str:
    """'Article 3s(2), point (g): ...' or 'Article 3s, paragraph 2(a): ...' -> 'g' / 'a'.

    Some entries cite two points in one cell ('... point (b): ... Article 3s(2), point (c): ...');
    every cited point is returned, in order, joined with '+'.
    """
    pts = []
    for m in _CITE.finditer(text):
        pts += [x for x in re.findall(r"\(([a-z]{1,2})\)", m.group(1)) if x not in pts]
    return "+".join(pts)


def _row_from_cells(cells: list[str]) -> Row | None:
    if len(cells) != 5:
        return None
    num, name, imo, grounds, date = (c.strip() for c in cells)
    num = num.strip(_QUOTES + " ").rstrip(".")
    imo = imo.strip(_QUOTES + " ")
    if not (num.isdigit() and re.fullmatch(r"\d{7}", imo) and "Article 3s" in grounds):
        return None
    flat = grounds.replace("\n", " ")
    return Row(
        number=int(num),
        name=name.strip(_QUOTES + " ").replace("\n", " "),
        imo=imo,
        grounds_point=grounds_point(flat),
        grounds_text=flat,
        applies_from=parse_date(date),
    )


_HEADER = re.compile(r"\bANNEX XLII\b(?!I)", re.I)
_ANNEX_TITLE = re.compile(r"^[‘']?ANNEX XLII$")
_NEXT_ANNEX = re.compile(r"^[‘']?ANNEX [IVXLC]+$|^(In )?Annex (?!XLII\b)[IVXLC]+ to Regulation")
_ADD = re.compile(r"following entr(?:y|ies) (?:is|are) added", re.I)
_REPLACE = re.compile(r"entr(?:y|ies) [\d ,and]+ (?:is|are) replaced by the following", re.I)
_DELETE_TABLE = re.compile(r"following entr(?:y|ies) (?:is|are) deleted", re.I)
_DELETED = re.compile(r"entr(?:y|ies)\s+((?:\d+(?:\s*,\s*|\s+and\s+)?)+)\s+(?:is|are)\s+deleted", re.I)
_FULL = re.compile(r"(Annex XLII\b(?!I).*is replaced by the following|following Annex is added)", re.I)


@dataclass
class Section:
    kind: str  # "full" | "delta" | "none"
    rows: list[Row] = field(default_factory=list)
    deleted: list[int] = field(default_factory=list)
    replaced_numbers: list[int] = field(default_factory=list)


def parse_section(html: str) -> Section:
    """Find the Annex XLII part of an act (or the consolidated text) and classify its rows."""
    i = html.find('id="anx_XLII"')
    if i >= 0:  # consolidated text: the annex is its own <div>
        j = html.find('id="anx_', i + 10)
        rows = [r for k, c in _events(html[i - 4: j if j > 0 else None]) if k == "row"
                for r in [_row_from_cells(c)] if r]
        return Section("full", rows)

    ev = _events(html)
    row_idx = [n for n, (k, c) in enumerate(ev) if k == "row" and _row_from_cells(c)]
    if not row_idx:
        # an act that only deletes would still have prose; look for it explicitly
        for n, (k, t) in enumerate(ev):
            if k == "text" and _HEADER.search(t) and re.search(r"amended as follows", t):
                raise ValueError("Annex XLII amended but no vessel rows parsed")
        return Section("none")
    first, last = row_idx[0], row_idx[-1]
    start = max(n for n in range(first) if ev[n][0] == "text" and _HEADER.search(ev[n][1]))
    end = len(ev)
    for n in range(last + 1, len(ev)):
        if ev[n][0] == "text" and _NEXT_ANNEX.search(ev[n][1]):
            end = n
            break

    head = ev[start][1]
    if _ANNEX_TITLE.match(head) and start > 0 and _FULL.search(ev[start - 1][1]):
        kind = "full"
    elif _FULL.search(head):
        kind = "full"
    elif re.search(r"amended as follows|following entries are added", head, re.I):
        kind = "delta"
    else:
        raise ValueError(f"cannot classify Annex XLII section starting {head!r}")

    sec = Section(kind)
    mode = "annex" if kind == "full" else None
    for k, c in ev[start:end]:
        if k == "text":
            if kind == "delta":
                if _ADD.search(c):
                    mode = "add"
                elif _REPLACE.search(c):
                    mode = "replace"
                    sec.replaced_numbers += [int(x) for x in re.findall(r"\d+", c.split("replaced")[0])]
                elif _DELETE_TABLE.search(c):
                    mode = "delete"
                for m in _DELETED.finditer(c):
                    sec.deleted += [int(x) for x in re.findall(r"\d+", m.group(1))]
            continue
        r = _row_from_cells(c)
        if r:
            if mode is None:
                raise ValueError(f"row {r.number} before any instruction")
            r.mode = mode
            sec.rows.append(r)
    sec.deleted += [r.number for r in sec.rows if r.mode == "delete"]
    sec.rows = [r for r in sec.rows if r.mode != "delete"]
    return sec


def parse_annex(html: str) -> list[Row]:
    """All Annex XLII vessel rows in a consolidated text or an amending act (added/replaced)."""
    return parse_section(html).rows


def parse_deletions(html: str) -> list[int]:
    """Entry numbers the act deletes from Annex XLII (from the prose, e.g. 'entries 14, 15 ... are deleted')."""
    return parse_section(html).deleted


def oj_date(html: str) -> dt.date:
    """Publication date of the act in the Official Journal, from its header."""
    m = re.search(r'class="oj-hd-date"[^>]*>\s*([0-9.]+)\s*<', html)
    if not m:
        raise ValueError("no oj-hd-date in document header")
    return parse_date(m.group(1))


def act_name(celex: str) -> str:
    return f"Regulation (EU) {celex[1:5]}/{int(celex[6:])}"


def source_url(celex: str) -> str:
    return f"https://eur-lex.europa.eu/eli/reg/{celex[1:5]}/{int(celex[6:])}/oj"


# --------------------------------------------------------------------------- history
@dataclass
class Vessel:
    imo: str
    names: list[str]
    package: str
    listed_on: dt.date
    oj_date: dt.date
    celex: str
    grounds_point: str
    delisted_on: dt.date | None = None
    delisted_by: str = ""

    def as_csv(self, current_name: str | None = None) -> dict:
        name = current_name or self.names[-1]
        return {
            "imo": self.imo,
            "name": name,
            "other_names": "; ".join(n for n in dict.fromkeys(self.names) if n != name),
            "package": self.package,
            "listed_on": self.listed_on.isoformat(),
            "oj_date": self.oj_date.isoformat(),
            "act": act_name(self.celex),
            "celex": self.celex,
            "grounds_point": self.grounds_point,
            "delisted_on": self.delisted_on.isoformat() if self.delisted_on else "",
            "delisted_by": act_name(self.delisted_by) if self.delisted_by else "",
            "imo_valid": int(imo_mod.is_valid(self.imo)),
            "source_url": source_url(self.celex),
        }


@dataclass
class ActInput:
    celex: str
    package: str
    oj_date: dt.date
    section: Section


@dataclass
class History:
    vessels: dict[str, Vessel]
    state: dict[int, Row]  # current annex, by entry number
    table: list[dict]  # reconciliation rows, one per act
    notes: list[str]
    snapshots: dict[str, dict[int, Row]]  # celex -> annex just after that act


def reconstruct(acts: list[ActInput]) -> History:
    """Walk the acts in order and rebuild the annex and every vessel's listing history."""
    vessels: dict[str, Vessel] = {}
    state: dict[int, Row] = {}
    table, notes, snaps = [], [], {}

    def imos(st):
        return {r.imo for r in st.values()}

    def first_seen(r: Row, a: ActInput):
        v = vessels.get(r.imo)
        if v is None:
            vessels[r.imo] = Vessel(r.imo, [r.name], a.package, r.applies_from, a.oj_date,
                                    a.celex, r.grounds_point)
            return True
        if v.delisted_on:
            notes.append(f"{a.celex}: IMO {r.imo} re-listed after delisting on {v.delisted_on}")
            v.delisted_on, v.delisted_by = None, ""
        return False

    top = 0  # highest entry number used so far
    for a in acts:
        sec = a.section
        expected = a.oj_date + dt.timedelta(days=1)
        # a skipped row (e.g. an IMO cell that is not 7 digits) would leave a gap in the numbering
        nums = sorted(r.number for r in sec.rows if r.mode in ("annex", "add"))
        want = list(range(1, len(nums) + 1)) if sec.kind == "full" else list(range(top + 1, top + 1 + len(nums)))
        if nums != want:
            notes.append(f"{a.celex}: entry numbers not contiguous ({nums[:3]}...{nums[-3:]}); "
                         f"a row may not have parsed")
        top = max([top, *nums])
        before = imos(state)
        new_imos, delisted, n_add, n_rep, n_del = 0, 0, 0, 0, 0
        if sec.kind == "full":
            new = {}
            for r in sec.rows:
                if r.number in new:
                    notes.append(f"{a.celex}: entry number {r.number} appears twice")
                new[r.number] = r
            for r in sec.rows:
                if r.imo not in before:
                    n_add += 1
                    new_imos += first_seen(r, a)
                    if r.applies_from != expected:
                        notes.append(f"{a.celex}: new entry {r.number} IMO {r.imo} applies from "
                                     f"{r.applies_from}, not {expected}")
                else:
                    v = vessels[r.imo]
                    if r.applies_from != v.listed_on:
                        notes.append(f"{a.celex}: IMO {r.imo} carried over with date {r.applies_from}"
                                     f" (first listed {v.listed_on}); earliest kept")
                    v.names.append(r.name)
                    if v.grounds_point != r.grounds_point:
                        notes.append(f"{a.celex}: IMO {r.imo} grounds point {v.grounds_point} -> "
                                     f"{r.grounds_point}; latest kept")
                    v.grounds_point = r.grounds_point
            old_by_imo = {}
            for n, r in state.items():
                old_by_imo.setdefault(r.imo, set()).add(n)
            renum = sum(1 for r in sec.rows if r.imo in old_by_imo and r.number not in old_by_imo[r.imo])
            if renum:
                notes.append(f"{a.celex}: {renum} carried-over entries changed number")
            for gone in sorted(before - {r.imo for r in sec.rows}):
                v = vessels[gone]
                v.delisted_on, v.delisted_by = expected, a.celex
                delisted += 1
                notes.append(f"{a.celex}: IMO {gone} dropped when the annex was replaced")
            state = new
        elif sec.kind == "delta":
            for n in sec.deleted:
                if n not in state:
                    raise ValueError(f"{a.celex}: deletes entry {n}, which is not in force")
                gone = state.pop(n)
                n_del += 1
                if gone.imo not in imos(state):
                    v = vessels[gone.imo]
                    v.delisted_on, v.delisted_by = expected, a.celex
                    delisted += 1
                else:
                    notes.append(f"{a.celex}: entry {n} deleted but IMO {gone.imo} stays under another entry")
            reps = [r for r in sec.rows if r.mode == "replace"]
            if sorted(r.number for r in reps) != sorted(sec.replaced_numbers):
                raise ValueError(f"{a.celex}: replaced rows {[r.number for r in reps]} != prose "
                                 f"{sec.replaced_numbers}")
            for r in reps:
                if r.number not in state:
                    raise ValueError(f"{a.celex}: replaces entry {r.number}, which is not in force")
                old = state[r.number]
                n_rep += 1
                if old.applies_from != r.applies_from:
                    notes.append(f"{a.celex}: entry {r.number} replaced with date {r.applies_from} "
                                 f"(was {old.applies_from})")
                state[r.number] = r
                if old.imo == r.imo:
                    v = vessels[old.imo]
                    v.names.append(r.name)
                    if v.grounds_point != r.grounds_point:
                        notes.append(f"{a.celex}: IMO {r.imo} grounds point {v.grounds_point} -> "
                                     f"{r.grounds_point}; latest kept")
                    v.grounds_point = r.grounds_point
                    continue
                # The entry keeps its number and date but now carries another IMO (a correction).
                # The new IMO inherits the entry's original listing; the old IMO, if it is no
                # longer under any entry, is recorded as removed by this act.
                notes.append(f"{a.celex}: entry {r.number} ({r.name}) IMO changed {old.imo} -> {r.imo}; "
                             f"new IMO keeps the entry's listing, old IMO marked delisted")
                src = vessels[old.imo]
                if r.imo not in vessels:
                    vessels[r.imo] = Vessel(r.imo, [r.name], src.package, src.listed_on, src.oj_date,
                                            src.celex, r.grounds_point)
                    new_imos += 1
                if old.imo not in imos(state):
                    src.delisted_on, src.delisted_by = expected, a.celex
                    delisted += 1
            for r in sec.rows:
                if r.mode != "add":
                    continue
                if r.number in state:
                    raise ValueError(f"{a.celex}: adds entry {r.number}, which is already in force")
                if r.imo in imos(state):
                    notes.append(f"{a.celex}: entry {r.number} adds IMO {r.imo}, already listed")
                state[r.number] = r
                n_add += 1
                new_imos += first_seen(r, a)
                if r.applies_from != expected:
                    notes.append(f"{a.celex}: new entry {r.number} IMO {r.imo} applies from "
                                 f"{r.applies_from}, not {expected}")
        snaps[a.celex] = dict(state)
        table.append({
            "celex": a.celex, "package": a.package, "kind": sec.kind,
            "oj_date": a.oj_date, "applies": expected, "rows_in_act": len(sec.rows),
            "entries_added": n_add, "entries_replaced": n_rep, "entries_deleted": n_del,
            "new_imos": new_imos, "imos_delisted": delisted,
            "entries_in_force": len(state), "imos_in_force": len(imos(state)),
        })
    return History(vessels, state, table, notes, snaps)


def compare(state: dict[int, Row], annex: list[Row]) -> list[str]:
    """Differences between a reconstructed annex and an official annex text (empty = equal)."""
    diffs = []
    off = {r.number: r for r in annex}
    a, b = {r.imo for r in state.values()}, {r.imo for r in annex}
    for x in sorted(a - b):
        diffs.append(f"IMO {x} in reconstruction, not in official text")
    for x in sorted(b - a):
        diffs.append(f"IMO {x} in official text, not in reconstruction")
    for n in sorted(set(state) | set(off)):
        s, o = state.get(n), off.get(n)
        if s is None or o is None:
            diffs.append(f"entry {n}: {'missing in reconstruction' if s is None else 'missing in official text'}")
        elif (s.imo, s.applies_from) != (o.imo, o.applies_from):
            diffs.append(f"entry {n}: reconstructed {s.imo} {s.applies_from}, official {o.imo} {o.applies_from}")
    return diffs


# --------------------------------------------------------------------------- loading
@dataclass
class Listed:
    imo: str
    name: str
    other_names: list[str]
    package: str
    listed_on: dt.date
    oj_date: dt.date
    act: str
    celex: str
    grounds_point: str
    delisted_on: dt.date | None
    delisted_by: str
    imo_valid: bool
    source_url: str


def load(path: Path | str = OUT_CSV) -> list[Listed]:
    """Read eu_vessels.csv with parsed dates."""
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out.append(Listed(
                imo=r["imo"], name=r["name"],
                other_names=[x for x in r["other_names"].split("; ") if x],
                package=r["package"],
                listed_on=dt.date.fromisoformat(r["listed_on"]),
                oj_date=dt.date.fromisoformat(r["oj_date"]),
                act=r["act"], celex=r["celex"], grounds_point=r["grounds_point"],
                delisted_on=dt.date.fromisoformat(r["delisted_on"]) if r["delisted_on"] else None,
                delisted_by=r["delisted_by"], imo_valid=r["imo_valid"] == "1",
                source_url=r["source_url"],
            ))
    return out


def ever_listed_imos(path: Path | str = OUT_CSV) -> set[str]:
    return {v.imo for v in load(path)}


# --------------------------------------------------------------------------- discovery
def discover() -> dict:
    """Ask CELLAR (2 SPARQL queries) for consolidated versions and amending acts of 833/2014."""
    q_cons = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?c WHERE {
  ?w cdm:resource_legal_id_celex ?c .
  ?w cdm:act_consolidated_consolidates_resource_legal ?b .
  ?b cdm:resource_legal_id_celex "32014R0833"^^<http://www.w3.org/2001/XMLSchema#string> .
} ORDER BY ?c"""
    q_amend = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?c ?d WHERE {
  ?a cdm:resource_legal_amends_resource_legal ?b .
  ?b cdm:resource_legal_id_celex "32014R0833"^^<http://www.w3.org/2001/XMLSchema#string> .
  ?a cdm:resource_legal_id_celex ?c .
  OPTIONAL { ?a cdm:work_date_document ?d }
} ORDER BY ?d"""
    return {"consolidated": sparql(q_cons), "amending": sparql(q_amend)}


# --------------------------------------------------------------------------- CLI
def build(cache_dir: Path = CACHE_DIR, offline: bool = False, extra_consolidated: list[str] = ()):
    acts = []
    for celex, pkg in ACTS:
        html = fetch(celex, cache_dir, offline=offline)
        acts.append(ActInput(celex, pkg, oj_date(html), parse_section(html)))
    for celex in CHECKED_NO_ANNEX:
        sec = parse_section(fetch(celex, cache_dir, offline=offline))
        if sec.kind != "none" or sec.deleted:
            raise ValueError(f"{celex} touches Annex XLII; add it to ACTS")
    hist = reconstruct(acts)
    consolidated = {}
    for c in sorted({CONSOLIDATED_LATEST, *CONSOLIDATED_CHECKS, *extra_consolidated}):
        consolidated[c] = parse_annex(fetch(c, cache_dir, offline=offline))
    return acts, hist, consolidated


def write_csv(hist: History, latest: list[Row], path: Path = OUT_CSV) -> list[dict]:
    current = {}
    for r in sorted(latest, key=lambda r: r.number):
        current.setdefault(r.imo, r.name)
    rows = [v.as_csv(current.get(v.imo)) for v in hist.vessels.values()]
    rows.sort(key=lambda r: (r["listed_on"], r["imo"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed-from", type=Path, help="copy already-downloaded CELEX .html files into the cache")
    ap.add_argument("--cache", type=Path, default=CACHE_DIR)
    ap.add_argument("--out", type=Path, default=OUT_CSV)
    ap.add_argument("--offline", action="store_true", help="never touch the network")
    ap.add_argument("--discover", action="store_true", help="list consolidated versions / amending acts via SPARQL")
    ap.add_argument("--consolidated", nargs="*", default=[],
                    help="extra consolidated versions to cross-check, e.g. 02014R0833-20250720")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.seed_from:
        print(f"seeded {len(seed_cache(args.seed_from, args.cache))} files into {args.cache}")
    if args.discover:
        found = discover()
        for k, rows in found.items():
            print(f"== {k} ({len(rows)})")
            for r in rows:
                print("  ", ", ".join(r.values()))
        return 0

    acts, hist, consolidated = build(args.cache, args.offline, args.consolidated)
    hdr = ["celex", "package", "kind", "oj_date", "applies", "rows_in_act", "entries_added",
           "entries_replaced", "entries_deleted", "new_imos", "imos_delisted",
           "entries_in_force", "imos_in_force"]
    print("\nReconciliation, Annex XLII of Regulation (EU) No 833/2014")
    print(" | ".join(hdr))
    for t in hist.table:
        print(" | ".join(str(t[h]) for h in hdr))

    # each consolidated version is compared with the state after the last act applying on/before it
    failed = False
    for c, annex in consolidated.items():
        vdate = dt.datetime.strptime(c.split("-")[1], "%Y%m%d").date()
        prior = [t["celex"] for t in hist.table if t["applies"] <= vdate]
        diffs = compare(hist.snapshots[prior[-1]], annex)
        uniq = len({r.imo for r in annex})
        print(f"\n{c}: {len(annex)} entries, {uniq} unique IMOs; vs state after {prior[-1]}: "
              f"{'IDENTICAL' if not diffs else f'{len(diffs)} DIFFERENCES'}")
        for d in diffs[:50]:
            print("   ", d)
        failed |= bool(diffs)

    latest = consolidated[max(consolidated)]
    rows = write_csv(hist, latest, args.out)
    dup = {}
    for r in latest:
        dup[r.imo] = dup.get(r.imo, 0) + 1
    per_date = {}
    for r in latest:
        per_date[r.applies_from] = per_date.get(r.applies_from, 0) + 1
    print(f"\n{max(consolidated)} per date of application: "
          + ", ".join(f"{d}: {n}" for d, n in sorted(per_date.items())))
    print("IMOs listed twice in the official text:", ", ".join(
        f"{i} (entries {', '.join(str(r.number) for r in latest if r.imo == i)})"
        for i, n in sorted(dup.items()) if n > 1) or "none")
    invalid = [r for r in rows if r["imo_valid"] == 0]
    delisted = [r for r in rows if r["delisted_on"]]
    csv_current = {r["imo"] for r in rows if not r["delisted_on"]}
    official = {r.imo for r in latest}
    if csv_current != official:
        failed = True
        print(f"CSV current set differs from {max(consolidated)}: "
              f"extra {sorted(csv_current - official)}, missing {sorted(official - csv_current)}")
    else:
        print(f"CSV current set equals the IMO set of {max(consolidated)} ({len(official)})")
    print(f"ever listed: {len(rows)} IMOs; currently listed: {len(rows) - len(delisted)}; "
          f"delisted: {len(delisted)}; invalid check digit: {len(invalid)}")
    for r in delisted:
        print(f"   delisted {r['imo']} {r['name']} on {r['delisted_on']} by {r['delisted_by']} "
              f"(listed {r['listed_on']})")
    for r in invalid:
        print(f"   invalid check digit: {r['imo']} {r['name']} ({r['act']})")
    gp = {}
    for r in rows:
        gp[r["grounds_point"]] = gp.get(r["grounds_point"], 0) + 1
    print("grounds point (all ever listed):", ", ".join(f"({k}) {v}" for k, v in sorted(gp.items())))
    if hist.notes:
        print("\nnotes:")
        for n in hist.notes:
            print("   ", n)
    print(f"\nwrote {args.out} ({len(rows)} rows)")
    if failed:
        print("RECONSTRUCTION DIFFERS FROM THE CONSOLIDATED TEXT", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

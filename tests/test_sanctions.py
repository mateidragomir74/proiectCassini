"""EU Annex XLII vessel list: parsing, history reconstruction and the committed CSV. No network."""
import datetime as dt
from pathlib import Path

import pytest

from shadowaudit.ais import imo
from shadowaudit.risk import sanctions as S

FIX = Path(__file__).parent / "fixtures" / "sanctions"
D = dt.date


def _html(name):
    return (FIX / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- parsing
def test_consolidated_rows_and_scope():
    rows = S.parse_annex(_html("consolidated_02014R0833-20260724.html"))
    assert [r.number for r in rows] == [1, 586, 616, 618]      # Annex XLIII row ignored
    r = rows[0]
    assert (r.name, r.imo, r.grounds_point, r.applies_from) == ("Angara", "9179842", "a", D(2024, 6, 25))
    assert r.grounds_text.startswith("Article 3s(2), point (a): transport goods")
    assert rows[1].imo == rows[2].imo == "9333670"              # listed twice in the official text
    assert rows[3].grounds_point == "a+g"                       # two points cited in one cell


def test_full_annex_act_old_wording_and_trailing_quote():
    html = _html("full_32024R1745.html")
    sec = S.parse_section(html)
    assert sec.kind == "full" and sec.deleted == []
    assert [(r.number, r.name, r.imo, r.grounds_point) for r in sec.rows] == [
        (1, "M/V Angara", "9179842", "a"), (27, "Kaliningrad", "9341067", "g")]
    assert sec.rows[1].applies_from == D(2024, 6, 25)           # "25.6.2024’"
    assert S.oj_date(html) == D(2024, 6, 24)


def test_delta_act_rows_modes_and_quotes():
    html = _html("delta_32025R1494.html")
    sec = S.parse_section(html)
    assert sec.kind == "delta"
    got = [(r.number, r.imo, r.mode, r.applies_from) for r in sec.rows]
    assert got == [
        (66, "9354301", "replace", D(2024, 12, 17)),            # "‘66."
        (304, "9308170", "replace", D(2025, 5, 21)),            # "21.5.2025’"
        (343, "9436018", "add", D(2025, 7, 20)),
        (447, "9250892", "add", D(2025, 7, 20)),
    ]
    assert sec.replaced_numbers == [66, 111, 112, 141, 283, 284, 304]
    assert S.oj_date(html) == D(2025, 7, 19)
    assert sec.rows[0].name == "Jaguar (formerly Zaliv Amerika)"


def test_deletions_from_prose():
    assert S.parse_deletions(_html("delta_32025R1494.html")) == [175, 176, 177]
    html = ('<p>Annex XLII to Regulation (EU) No 833/2014 is amended as follows:</p>'
            '<table><tr><td><p>1.</p></td><td><p>Entries 14, 15, 260 and 329 are deleted;</p></td></tr></table>'
            '<table><tr><td><p>2.</p></td><td><p>the following entries are added:</p>'
            '<table><tr><td><p>‘558.</p></td><td><p>X</p></td><td><p>9436018</p></td>'
            '<td><p>Article 3s(2), point (b):</p><p>transport</p></td><td><p>24.10.2025’</p></td></tr>'
            '</table></td></tr></table>')
    assert S.parse_deletions(html) == [14, 15, 260, 329]
    assert S.parse_deletions('<p>entry 629 is deleted;</p>') == []   # no Annex XLII section at all


@pytest.mark.parametrize("text, point", [
    ("Article 3s(2), point (b): transport crude oil", "b"),
    ("Article 3s, paragraph 2(a): transport goods", "a"),
    ("Article 3s, paragraph 2(2), point (b): transport crude oil", "b"),   # as printed for entry 217
    ("Article 3s(2), point (b): oil. Article 3s(2), point (c): energy", "b+c"),
])
def test_grounds_point(text, point):
    assert S.grounds_point(text) == point


# ---------------------------------------------------------------- history
def _row(n, i, d, mode, name=None):
    return S.Row(n, name or f"V{n}", i, "b", "Article 3s(2), point (b): x", d, mode)


def test_history_with_reused_entry_number_and_corrected_imo():
    d1, d2, d3, d4 = D(2025, 1, 2), D(2025, 3, 2), D(2025, 6, 2), D(2025, 9, 2)
    acts = [
        S.ActInput("X1", "p1", d1 - dt.timedelta(days=1), S.Section("full", [
            _row(1, "1000001", d1, "annex"), _row(2, "1000002", d1, "annex"),
            _row(3, "1000003", d1, "annex")])),
        # entry 2 deleted, entry 4 added
        S.ActInput("X2", "p2", d2 - dt.timedelta(days=1), S.Section("delta", [
            _row(4, "1000004", d2, "add")], deleted=[2])),
        # entry number 2 reused for a new vessel; entry 3's IMO corrected, date kept
        S.ActInput("X3", "p3", d3 - dt.timedelta(days=1), S.Section("delta", [
            _row(3, "1000033", d1, "replace"), _row(2, "1000005", d3, "add")],
            replaced_numbers=[3])),
        # deleting entry 2 again removes the NEW vessel, not the one delisted in X2
        S.ActInput("X4", "p4", d4 - dt.timedelta(days=1), S.Section("delta", [], deleted=[2])),
    ]
    h = S.reconstruct(acts)
    v = h.vessels
    assert (v["1000002"].delisted_on, v["1000002"].delisted_by) == (d2, "X2")
    assert (v["1000005"].listed_on, v["1000005"].celex) == (d3, "X3")
    assert (v["1000005"].delisted_on, v["1000005"].delisted_by) == (d4, "X4")
    assert (v["1000033"].listed_on, v["1000033"].celex) == (d1, "X1")   # inherits the entry's listing
    assert v["1000003"].delisted_by == "X3"
    assert {r.imo for r in h.state.values()} == {"1000001", "1000033", "1000004"}
    assert [t["entries_in_force"] for t in h.table] == [3, 3, 4, 3]


def test_history_duplicate_imo_not_delisted_while_another_entry_holds_it():
    d1, d2 = D(2025, 1, 2), D(2025, 3, 2)
    acts = [
        S.ActInput("X1", "p1", d1, S.Section("full", [_row(1, "1000001", d1, "annex")])),
        S.ActInput("X2", "p2", d2 - dt.timedelta(days=1), S.Section("delta", [
            _row(2, "1000001", d2, "add")])),
        S.ActInput("X3", "p3", d2, S.Section("delta", [], deleted=[2])),
    ]
    h = S.reconstruct(acts)
    assert h.vessels["1000001"].listed_on == d1 and h.vessels["1000001"].delisted_on is None


def test_deleting_an_entry_not_in_force_fails():
    d1 = D(2025, 1, 2)
    acts = [S.ActInput("X1", "p1", d1, S.Section("full", [_row(1, "1000001", d1, "annex")])),
            S.ActInput("X2", "p2", d1, S.Section("delta", [], deleted=[7]))]
    with pytest.raises(ValueError):
        S.reconstruct(acts)


# ---------------------------------------------------------------- committed CSV
CSV = Path(__file__).resolve().parents[1] / "data" / "sanctions" / "eu_vessels.csv"


@pytest.fixture(scope="module")
def listed():
    return S.load(CSV)


def test_csv_imos(listed):
    imos = [v.imo for v in listed]
    assert len(imos) == len(set(imos)) > 600
    for v in listed:
        assert len(v.imo) == 7 and v.imo.isdigit()
        assert v.imo_valid == imo.is_valid(v.imo)


def test_csv_dates(listed):
    act_dates = {D(2024, 6, 25), D(2024, 12, 17), D(2025, 2, 25), D(2025, 5, 21), D(2025, 7, 20),
                 D(2025, 10, 24), D(2025, 12, 19), D(2026, 4, 24), D(2026, 7, 24)}
    for v in listed:
        assert v.listed_on in act_dates
        assert v.oj_date <= v.listed_on
        assert v.delisted_on is None or v.delisted_on > v.listed_on
        assert v.source_url.endswith(f"/{int(v.celex[6:])}/oj")
    assert [v.listed_on for v in listed] == sorted(v.listed_on for v in listed)


def test_csv_ever_listed(listed):
    assert S.ever_listed_imos(CSV) == {v.imo for v in listed}

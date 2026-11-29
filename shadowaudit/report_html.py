"""One self-contained, printable HTML page for a vessel report (inline CSS, radar crops as base64 PNG).

Use the browser's "Print to PDF" for the PDF export.
"""
from __future__ import annotations

import base64
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Same favicon as the rest of the site (teal ring with a check).
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' "
           "cy='16' r='12' fill='none' stroke='%232fc79f' stroke-width='3'/%3E%3Cpath d='M10.5 16.5l4 4 7.5-8.5' "
           "fill='none' stroke='%232fc79f' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")

# Reports live at demo/vessels/<imo>.html, two levels below the site root.
NAV = '<p class="nav"><a href="../../">&larr; ShadowAudit</a> &middot; <a href="../../app.html">Open the map</a></p>'

TIER_COLOUR = {"critical": "#b3261e", "high": "#b34700", "medium": "#8a6900", "low": "#3b7d3b"}

CSS = """
*{box-sizing:border-box}
body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1b2430;margin:0;background:#eef1f5}
main{max-width:900px;margin:24px auto;background:#fff;padding:32px 40px;border:1px solid #d5dbe3}
h1{margin:0 0 4px;font-size:26px} h2{font-size:16px;margin:28px 0 8px;border-bottom:2px solid #1b2430;padding-bottom:4px}
.sub{color:#51606f;margin:0}
.badge{display:inline-block;background:#fff3cd;border:2px solid #b58a00;color:#6b4e00;font-weight:700;
  padding:4px 10px;margin:12px 0 0;letter-spacing:.04em}
.score{display:flex;align-items:center;gap:18px;margin:8px 0}
.score b{font-size:44px;line-height:1}
.tier{color:#fff;font-weight:700;padding:3px 12px;text-transform:uppercase;letter-spacing:.05em}
table{border-collapse:collapse;width:100%} th,td{border:1px solid #cfd6df;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#eef1f5;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
td.n{text-align:right;white-space:nowrap}
.chips{display:flex;flex-wrap:wrap;gap:14px} figure{margin:0;width:176px}
figure img{width:160px;height:160px;image-rendering:pixelated;border:1px solid #1b2430;display:block}
figcaption{font-size:11px;color:#51606f;word-break:break-all}
.disc{margin-top:28px;padding:10px 12px;background:#eef1f5;border-left:4px solid #1b2430;font-size:13px}
.credits{margin-top:14px;font-size:11px;color:#51606f}
.muted{color:#51606f}
tr.waived td{color:#666f7b;background:#f6f7f9}tr.waived td.what,tr.waived td.pts{text-decoration:line-through}
.waive-note{color:#5b3fa0;font-weight:600}
.nav{margin:0 0 18px;font-size:13px} .nav a{color:#1b5e8a;text-decoration:none;font-weight:600}
.nav a:hover,.nav a:focus-visible{text-decoration:underline}
@media print{body{background:#fff} .nav{display:none} main{border:0;margin:0;padding:0;max-width:none}
  h2,table,figure{break-inside:avoid} tr{break-inside:avoid} .badge,.tier,th{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def _chip_uri(chip: dict, root: Path) -> str | None:
    try:
        data = (root / chip["path"]).read_bytes()
    except OSError:
        return None
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _pos(s: dict) -> str:
    p = s.get("location") or s.get("last_position")
    return f"{p[0]:.4f}, {p[1]:.4f}" if p else ""


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def render_report_html(report: dict, root: Path = ROOT) -> str:
    e = escape
    cov = report["coverage"]
    tier = report["risk_tier"]
    demo = report["data_mode"] != "REAL"
    w = report["window"]
    name = report.get("name") or "Unnamed vessel"

    badge = ('<div class="badge">DEMO SCENARIO &mdash; SIMULATED AIS. The vessel, its identity and its AIS '
             'messages are invented; the radar images are real Sentinel-1 data.</div>') if demo else ""

    coverage = (f"Present in {cov['sentinel1_passes_over_track']} processed Sentinel-1 passes (by AIS, on radar or silent at the pass); "
                f"on radar in {cov['seen_on_radar']}; AIS silent at {cov['ais_silent_at_pass']}. "
                f"Coverage confidence: <b>{e(cov['coverage_confidence'])}</b>.")

    rows = []
    for s in report["signals"]:
        what = e(s["type"].replace("_", " "))
        if s.get("injected"):
            what += ' <span class="muted">(planted)</span>'
        scene = e(s.get("sentinel1_scene_id") or "")
        tgt = f" / {e(s['target'])}" if s.get("target") else ""
        waived = bool(s.get("waived"))
        why = e(s["explanation"])
        if waived:
            why += " <span class='waive-note'>(not counted)</span>"
        rows.append(f"<tr class='{'waived' if waived else ''}'><td>{e(s['timestamp_utc'] or '')}</td>"
                    f"<td class='what'>{what}</td><td>{why}</td>"
                    f"<td class='muted'>{_pos(s)}<br>{scene}{tgt}</td><td class='n pts'>+{s['weight']}</td></tr>")
    timeline = ("<table><tr><th>Time (UTC)</th><th>Indicator</th><th>Why it matters</th><th>Where / scene</th>"
                "<th>Points</th></tr>" + "".join(rows) + "</table>") if rows else \
        "<p>No risk signals were recorded for this vessel in the audit window.</p>"

    gc = report.get("gnss_interference_context") or {}
    gnss = ""
    if gc.get("transited_jamming_zone"):
        # A penalty is one indicator type waived in one zone (audit._interference_context): a type
        # scores once however often it repeats, so 2 struck-through position jumps can be 1 penalty.
        waived = [s for s in report["signals"] if s.get("waived")]
        kinds = ", ".join(dict.fromkeys(s["type"].replace("_", " ") for s in waived))
        gnss = ("<p class='waive-note'>GNSS interference: this vessel's position anomalies fell inside a zone where "
                "several vessels showed the same anomaly. "
                f"{_plural(int(gc.get('false_positive_penalties_waived', 0)), 'penalty', 'penalties')} waived"
                f"{' (' + e(kinds) + ')' if kinds else ''}, covering "
                f"{_plural(len(waived), 'signal', 'signals')} struck through below; "
                "each indicator type counts once however often it repeats.</p>")

    prow = "".join(
        f"<tr><td>{e(p['acquired'] or '')}</td><td>{'yes' if p['seen_by_ais'] else 'no'}</td>"
        f"<td>{'yes' if p['on_radar'] else 'no'}</td><td>{'yes' if p['silent'] else 'no'}</td></tr>"
        for p in report["passes"])
    passes = ("<table><tr><th>Pass (UTC)</th><th>AIS position at pass</th><th>Matched on radar</th>"
              f"<th>AIS silent</th></tr>{prow}</table>") if prow else "<p>No processed passes in the window.</p>"

    figs = []
    for c in report["radar_chips"]:
        uri = _chip_uri(c, root)
        if uri:
            figs.append(f"<figure><img src='{uri}' alt='radar crop {e(c['target'])}'>"
                        f"<figcaption>{e(c['target'])}<br>{e(c['scene'])}</figcaption></figure>")
    chips = f"<div class='chips'>{''.join(figs)}</div>" if figs else "<p>No radar crops available.</p>"

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vessel report - {e(name)} - IMO {e(report['imo'])}</title>
<link rel="icon" href="{FAVICON}"><style>{CSS}</style></head>
<body><main>
{NAV}
<h1>{e(name)}</h1>
<p class="sub">IMO {e(report['imo'])} &middot; MMSI {e(str(report['mmsi']))} &middot;
Audit window {e(w['from'])} to {e(w['to'])} ({report['audit_window_days']} days)</p>
{badge}
<h2>Risk score</h2>
<div class="score"><b>{report['risk_score']}</b><span class="tier" style="background:{TIER_COLOUR.get(tier, '#555')}">{e(tier)}</span>
<span class="muted">highest alert score for this vessel in the window (0-100)</span></div>
<h2>Coverage</h2>
<p>{coverage}</p>
{passes}
<h2>Timeline of signals</h2>
{gnss}
{timeline}
<h2>Radar crops</h2>
{chips}
<div class="disc">{e(report['disclaimer'])}</div>
<p class="credits">Data: contains modified Copernicus Sentinel-1 data, accessed via Microsoft Planetary Computer.
Map data &copy; OpenStreetMap contributors (ODbL).</p>
</main></body></html>
"""

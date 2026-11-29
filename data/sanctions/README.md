# EU sanctioned vessels (`eu_vessels.csv`)

Every vessel ever listed in **Annex XLII of Council Regulation (EU) No 833/2014** ("List of vessels
referred to in Article 3s"), one row per IMO number, with the date its listing applied. Built
2026-11-28 from the primary legal texts; the current list matches the consolidated text of
**24.7.2026** (`02014R0833-20260724`), the newest consolidated version on that date.

Source: the nine amending regulations that touch Annex XLII (2024/1745, 2024/3192, 2025/395,
2025/932, 2025/1494, 2025/2033, 2025/2618, 2026/506, 2026/1848), fetched as XHTML from the
Publications Office repository (`http://publications.europa.eu/resource/celex/<CELEX>`), because
EUR-Lex pages answer scripts with a bot challenge. Each reconstructed annex was checked against the
consolidated versions of 25.6.2024, 17.12.2024, 25.2.2025, 21.5.2025, 20.7.2025, 24.10.2025,
19.12.2025, 24.4.2026 and 24.7.2026 (entry number, IMO and date): all identical.

| Column | Meaning |
|---|---|
| `imo` | IMO number as printed in the annex (kept even if the check digit fails) |
| `name`, `other_names` | name in the newest annex text where the vessel appears; other spellings seen in earlier acts (`; `-separated) |
| `package`, `act`, `celex`, `source_url` | the act that first listed the vessel |
| `listed_on` | the annex's own "Date of application" column for the vessel's first entry |
| `oj_date` | publication date of that act in the Official Journal (from the act's header). A model cutoff should use this earlier date |
| `grounds_point` | point(s) of Article 3s(2) cited, newest text (`b+c` = both) |
| `delisted_on`, `delisted_by` | set when the vessel's last entry was deleted (date = that act's application date) |
| `imo_valid` | 1 if the IMO check digit is correct (`shadowaudit.ais.imo.is_valid`) |

One special case: in Regulation 2025/1494 entry 304 ("Ocean Jupiter") was replaced with the same
name and date (21.5.2025) but a different IMO (7381556 → 9308170). Here 9308170 inherits the
entry's original listing (2025/932, 21.5.2025). 7381556 is kept, marked as delisted by 2025/1494.

Rebuild (cache in `cache/eurlex/`, at most one request per document, 1 s apart):

```
python -m shadowaudit.risk.sanctions [--seed-from DIR] [--offline]
python -m shadowaudit.risk.sanctions --discover   # list consolidated versions / amending acts (SPARQL)
```

The command prints a reconciliation table and exits non-zero if the reconstruction differs from the
consolidated annex. In code: `shadowaudit.risk.sanctions.load()` and `ever_listed_imos()`.

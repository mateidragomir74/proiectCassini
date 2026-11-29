# 3. Dovada noastră: pipeline-ul ShadowAudit pe o scenă reală peste Varna

Rulat pe 2026-11-28 cu `python -m shadowaudit.detect_pass --scene <ID>`, cu codul de pe `hackathon-build`
(commit `2cbc752`, cu `core_db = 8`). Detalii și surse: [research/03-detectie-cfar.md](../research/03-detectie-cfar.md).

| | |
|---|---|
| Scena | `S1C_IW_GRDH_1SDV_20261124T155932_20261124T155957_010481_014F2A` |
| Satelit, ora | Sentinel-1C, 24 nov 2026, 15:59 UTC (17:59 ora României), orbită ascendentă |
| Zona | Varna, de la Kaliakra până la sud de Varna; 100% din mare acoperită |
| Rezultat | **14 ținte** de mărimea unei nave (plus o platformă de gaz fixă; 15 ținte radar în total), cu lungimi estimate între ~80 și ~215 m |
| Sursa datelor | Microsoft Planetary Computer (Copernicus Sentinel-1, gratuit). Oricine poate verifica scena după ID |

## Imagini

- [img/varna_20261124_chips.png](img/varna_20261124_chips.png): decupaj radar pentru fiecare țintă. Fiecare
  navă apare ca o pată albă clară pe marea gri. T002 are crucea tipică unui reflector metalic foarte
  puternic (+31 dB).
- [img/varna_20261124_overview.jpg](img/varna_20261124_overview.jpg): toată zona, cu țintele încercuite.
  Uscatul e mascat (maro).
- [img/varna_20261124_targets.geojson](img/varna_20261124_targets.geojson): coordonatele, lungimea, orientarea
  și intensitatea fiecărei ținte. Se deschide direct pe geojson.io.

## Ce se vede

- **T007–T014:** un grup de 8 ținte în fața portului Varna, consistent cu zona de ancoraj unde navele își
  așteaptă rândul la dană.
- **T001, T005, T006, T015:** ținte izolate în larg.
- **T002, T003:** lângă coasta de la Balcic / Kavarna. **T004:** lângă Kaliakra.

## Ce NU putem spune încă (fiți cinstiți cu asta)

- **Nu avem AIS pentru ora scenei**, deci nu știm care dintre cele 15 ținte transmiteau AIS și care nu.
  aisstream.io e doar live și nu păstrează istoric. Fără AIS, nu numim nicio țintă „suspectă”.
- **Lungimile sunt aproximative.** Lățimile (~50–65 m) sunt umflate de rezoluția radarului, nu sunt lățimi
  reale.
- **Neverificat:** T002, foarte strălucitoare și aproape de coastă, poate fi o navă sau o structură fixă.
  Marea era destul de agitată în ziua aceea (textură vizibilă), deci o țintă slabă poate fi și falsă.

## Pasul următor: AIS înregistrat la trecerea satelitului

Trecerile peste Varna se repetă regulat, cam la 6 zile pe același tip de orbită, mereu la ~04:13 UTC
(descendent) și ~15:59 UTC (ascendent). Estimări pe baza ciclului de 12 zile, de confirmat cu
`detect_pass --list`:

| Data estimată | Ora UTC | Ora României | Satelit |
|---|---|---|---|
| 29 nov 2026 | ~04:13 | ~06:13 | Sentinel-1D, descendent |
| 30 nov 2026 | ~15:59 | ~17:59 | Sentinel-1D, ascendent |
| 5 dec 2026 | ~04:13 | ~06:13 | Sentinel-1C, descendent |
| 6 dec 2026 | ~15:59 | ~17:59 | Sentinel-1C, ascendent |

Porniți `python -m shadowaudit.ais.recorder` (ramura `hackathon-build`) cu cel puțin o oră înainte și până la o
oră după. Când scena apare pe Planetary Computer, rulați `match_pass`. Atunci avem o dovadă completă,
radar + AIS, cu date reale, pentru Varna.

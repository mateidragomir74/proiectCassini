# research/: de ce funcționează ShadowAudit

Pentru fiecare funcționalitate din cod și fiecare idee din `TODO.md` ai aici trei lucruri:
**ce face** (exact cum e în cod), **de ce funcționează** (cu sursă) și **ce tool folosește**.
Tool-urile sunt marcate separat: cele de pe lista CASSINI și cele din afara ei.

Stadiul codului: branch-ul `hackathon-build`, commit-urile `82c5a03`, `2cbc752` și `5ae28f0`, citit pe 2026-11-28.

## Legendă

| Semn | Înseamnă |
|---|---|
| ✅ | afirmație susținută de o sursă (link în text) |
| 🧮 | calculat de noi din date publice (calculul e scris, poate fi verificat) |
| ⚠️ | sursele se contrazic sau sunt parțiale (explicat în text) |
| ❓ | **gaură**: n-am găsit sursă sau lipsește o decizie de la echipă. Toate sunt adunate în [intrebari-deschise.md](intrebari-deschise.md) |

## Fișiere

| Fișier | Ce acoperă | Cod |
|---|---|---|
| [01-sentinel1-date.md](01-sentinel1-date.md) | de unde vin imaginile radar și de ce Sentinel-1 | `s1/catalog.py`, `s1/grd.py`, `aoi.py` |
| [02-masca-de-coasta.md](02-masca-de-coasta.md) | separarea mării de uscat | `coast.py` |
| [03-detectie-cfar.md](03-detectie-cfar.md) | detectorul de nave | `ships.py`, `detect_pass.py`, `render.py` |
| [04-ais-inregistrare.md](04-ais-inregistrare.md) | înregistrarea AIS live | `ais/recorder.py`, `ais/store.py` |
| [05-ais-sintetic.md](05-ais-sintetic.md) | traficul fals pentru demo și de ce nu poate fi confundat cu cel real | `ais/synthetic.py`, `ais/imo.py` |
| [06-cross-reference-ais-radar.md](06-cross-reference-ais-radar.md) | potrivirea AIS cu radarul, țintele întunecate, AIS oprit, lipsa ecoului radar | `xref.py`, `match_pass.py` |
| [07-problema-si-piata.md](07-problema-si-piata.md) | dovada că problema e reală: flota-umbră, sancțiuni, spoofing, cine mai face asta | – |
| [08-tool-uri-cassini.md](08-tool-uri-cassini.md) | ce tool-uri de pe lista CASSINI folosim și ce nu | – |
| [09-idei-din-todo.md](09-idei-din-todo.md) | ce e planificat, ce susține fiecare idee și ce nu are încă sursă | – |
| [10-scor-ai.md](10-scor-ai.md) | scor de risc învățat din lista UE de nave sancționate și din istoricul GFW (experimental), cu rezultate, limite și ce NU se spune la pitch | `risk/` |
| [intrebari-deschise.md](intrebari-deschise.md) | **găurile: întrebări pentru echipă** | – |

Folderul [`../pitch/`](../pitch/) folosește doar ce e aici. Problema din Marea Neagră e în [07](07-problema-si-piata.md), ce vede Sentinel-1 în [01](01-sentinel1-date.md) și [03](03-detectie-cfar.md), iar prima rulare reală (Varna, 24 nov 2026) tot în [03](03-detectie-cfar.md).

## Rezumat în 6 rânduri

1. **Metoda nu e inventată de noi.** EMSA rulează exact asta operațional din 2007: detecție de nave din Sentinel-1, apoi corelare cu AIS și etichetare „correlated” sau „uncorrelated” ([EMSA](https://emsa.europa.eu/csn-menu.html)).
2. **Detectorul (CFAR) e metoda clasică din literatură.** E „aproape omniprezent” în detecția de nave din radar ([Pappas et al. 2018](https://consensus.app/papers/details/w:6fe98747-25a5-40f7-b05a-2f5d87ebc19e/?utm_source=claude_code)).
3. **Limita cunoscută:** pe Sentinel-1, rata de detecție e de peste 80% la nave mai mari de 60 m și scade până la 40% la navele mici ([Pelich et al. 2019](https://consensus.app/papers/details/w:fa388c07-8dc1-497d-9d32-9350288d17bc/?utm_source=claude_code)).
4. **Problema e reală și crește.** UE a listat peste 670 de nave din flota-umbră până în pachetul 21 de sancțiuni (iulie 2026), iar pachetul 22 propune peste 70 în plus ([Consilium](https://www.consilium.europa.eu/en/press/press-releases/2026/07/23/21st-package-of-sanctions-eu-hits-russian-energy-financial-services-and-crypto-hard/), [Skuld](https://www.skuld.com/topics/legal/sanctions/russia/eu-sanctions-21st-sanctions-package-against-russia/)).
5. **Cea mai mare gaură față de hackathon:** imaginile vin de pe Microsoft Planetary Computer și AIS-ul de pe aisstream.io. **Niciunul nu e pe lista de tool-uri CASSINI.** Detalii în [08](08-tool-uri-cassini.md).
6. **Scor învățat (experimental):** pe 25 de nave listate în 2026 cu activitate în Marea Neagră în GFW, 8 erau peste pragul 90 în ziua dinaintea listării, dar 8 din 119 nave de comparație au fost semnalate la fel; PR-AUC 0,346 (IÎ 95 % 0,202–0,558) față de 0,174 întâmplător, 2026-11-28 ([10](10-scor-ai.md)). Rezultat de prototip, nu o predicție.

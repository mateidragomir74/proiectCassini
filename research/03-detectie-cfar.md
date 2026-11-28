# 03: Detectorul de nave CFAR (`ships.py`, `detect_pass.py`, `render.py`)

## Ce face codul (parametri exacți din `DetectorSettings`)

| Parametru | Valoare | Rol |
|---|---|---|
| `window_px` | 51 (≈1 km la 20 m) | fereastra din care se estimează statistica mării |
| `guard_px` | 15 (≈300 m) | pătratul din centru exclus din statistică, ca nava să nu-și umfle singură fundalul |
| `k_std` | 5,0 | un pixel e candidat dacă intensitatea > media + 5σ |
| `min_db` | 5,0 dB | ... și e cu cel puțin 5 dB peste medie |
| `peak_db` | 11,0 dB | o țintă trebuie să aibă cel puțin un pixel cu 11 dB peste medie |
| `core_db` | 8,0 dB | mărimea se măsoară doar pe pixelii aflați la cel mult 8 dB sub vârf |
| `min_len_m` / `max_len_m` | 20 m / 400 m | lungimi plauzibile de navă |
| `shore_buffer_m` | 400 m | ignoră tot ce e mai aproape de mal de atât |

Pașii:
1. Media și abaterea standard locale, calculate doar pe pixeli de mare, prin filtre-cutie: fereastra exterioară minus cea de gardă.
2. Pixelii candidați se grupează în ținte (vecinătate de 8 pixeli).
3. Orientarea și dimensiunea fiecărei ținte se calculează din momentele de ordin 2 ale nucleului luminos.
4. Rezultatul e `targets.geojson` (lon/lat, lungime, lățime, orientare, dB peste fundal, distanța până la mal), plus `overview.png` și `chips.png`.

## De ce funcționează

### CFAR e metoda de referință
- ✅ Detectoarele CFAR (constant false alarm rate), cu diverse modele statistice ale mării, sunt „aproape omniprezente” în literatura de detecție de nave din SAR. Topologia clasică e exact cea din cod: fereastră glisantă, bandă de gardă și fundal ([Pappas et al. 2018](https://consensus.app/papers/details/w:6fe98747-25a5-40f7-b05a-2f5d87ebc19e/?utm_source=claude_code)).
- ✅ Recenzia a 177 de lucrări (Li et al. 2022) compară explicit CFAR-ul clasic, nesupervizat, cu metodele deep learning, care sunt supervizate și cer date etichetate ([Li et al. 2022](https://consensus.app/papers/details/w:bcfa9d4e-deb7-4d85-a6c8-aaea526cd2d8/?utm_source=claude_code)). Avantajul pentru noi: CFAR merge **fără date de antrenare**, deci e realist în 48 de ore.

### Limitele cunoscute (de spus deschis la pitch)
- ✅ **Modelul statistic contează.** Codul folosește CFAR „cu doi parametri”, adică medie + k·σ, ceea ce presupune implicit un fundal aproximativ gaussian. Literatura arată că, atunci când fundalul real diferă de distribuția presupusă, performanța CFAR-ului parametric scade. Alternativele propuse sunt distribuții gamma, Weibull, log-normal, G⁰ sau CFAR neparametric ([Meng 2025](https://consensus.app/papers/details/w:8940ff20-dd83-48ee-80a3-9b329bdde02e/?utm_source=claude_code)).
- ✅ **Starea mării influențează alarmele false.** Pragul se poate ajusta după vârsta valurilor (wave age), cu reducere drastică a alarmelor false ([Bezerra et al. 2023](https://consensus.app/papers/details/w:3a97520b-4ebc-497a-8897-549e63bedec8/?utm_source=claude_code)).
- ✅ **Mărimea navei:** pe Sentinel-1, detecția e de peste 80% la nave de peste 60 m și scade până la 40% la cele mici ([Pelich et al. 2019](https://consensus.app/papers/details/w:fa388c07-8dc1-497d-9d32-9350288d17bc/?utm_source=claude_code)). Un CFAR clasic detectează mai puțin de jumătate din câte detectează metodele polarimetrice la navele mici ([Shin et al. 2024](https://consensus.app/papers/details/w:5311bf18-17c8-43e0-88e0-f7541ee6a82f/?utm_source=claude_code)).
  → **Formulare sigură pentru pitch:** „vedem în mod fiabil navele comerciale mari (tancuri, vrachiere), nu bărcile mici”. Pentru flota-umbră, adică petroliere, asta e exact ținta.

### Măsurarea mărimii
- 🧮 Pentru o bară uniformă de lungime L, abaterea standard a pixelilor de-a lungul ei e L/√12. Codul inversează relația: L = √12 · σ_axa_lungă. Asta e matematică exactă pentru o formă de bară. O navă reală nu e o bară uniformă, deci rezultatul e o estimare.
- Măsurarea pe nucleul luminos (`core_db = 8`) a fost introdusă în commit-ul `2cbc752`, pentru că lobii laterali ai radarului, adică strălucirea din jurul unei ținte foarte puternice, trec și ei testul CFAR și lungeau navele. ❓ **N-am atașat o sursă externă pentru valoarea de 8 dB.** E o alegere empirică a echipei. Ar trebui scris pe ce scene a fost testată.
- ❓ **Lungimea estimată nu e validată față de lungimile reale din AIS.** Odată ce avem AIS real la o trecere, `xref.json` permite comparația directă: lungimea radar față de `length_m` din AIS, pe țintele potrivite. Asta ar fi o cifră de validare excelentă pentru pitch.

### Zona-tampon de 400 m de lângă mal
- Scopul e scris în cod: diguri, cheiuri.
- ⚠️ **README-ul vechi spune 250 m, codul spune 400 m.** Deja notat în TODO. Trebuie o decizie.
- Consecința: navele ancorate foarte aproape de mal sau la cheu **nu sunt detectate deloc**. Pentru flota-umbră contează puțin, pentru că transferurile ship-to-ship și ancorajele suspecte se fac în larg.

## Tool-uri

| Ce | Tool | Pe lista CASSINI? |
|---|---|---|
| Statistici, etichetare | `numpy`, `scipy.ndimage` | – |
| Imagini | `Pillow` | – |
| Alternativă de pe listă | **FlyPix AI** (detecție de obiecte în imagini satelitare, are API și SDK Python, după pagina Tools CASSINI) | ❓ neîncercat. Nu știm dacă suportă SAR sau doar optic |
| Alternativă de pe listă | **APEx Algorithm Catalogue** (algoritmi openEO pe CDSE) | ❓ n-am verificat dacă are un detector de nave SAR gata făcut |

### Ce rate de detecție dă literatura pentru Sentinel-1
- ✅ Paolo et al. 2024 (Global Fishing Watch, Nature), din descrierea setului de date: 2 petabytes de imagini Sentinel-1 și Sentinel-2 (2017–2021), 67 de milioane de fragmente de imagine, 53 de miliarde de poziții AIS. Detectarea obiectelor are peste 97% acuratețe, iar estimarea lungimii R² 0,84. **Detecția depășește 70% pentru nave de 25 m și 90% pentru nave de 50 m sau mai mari** ([date de antrenare](https://consensus.app/papers/details/w:a6e82195-f7a2-4251-8d39-4b9871670ef9/?utm_source=claude_code)).
  - ⚠️ Ei folosesc rețele neuronale, nu CFAR. Cifrele lor sunt un plafon a ce se poate scoate din Sentinel-1, nu performanța detectorului nostru.
- ✅ GFW: rezoluția *„lets us see the majority of vessels whose length is greater than 15 meters”* ([GFW: Dark Vessels](https://globalfishingwatch.org/research-project-dark-vessels/)).

## Prima rulare pe o scenă reală (2026-11-28)

- Scena: `S1C_IW_GRDH_1SDV_20261124T155932_20261124T155957_010481_014F2A` (24 nov 2026, 15:59 UTC, ascendent), zona `varna`, `sea_share_imaged = 1.0`.
- ⚠️ **Versiunea de cod:** `targets.geojson` înregistrează setările, inclusiv `core_db = 8.0`. Parametrul ăsta există doar pe `hackathon-build` (commit `2cbc752`), deci rularea a folosit codul de pe acea ramură, nu de pe `main`. Celelalte setări sunt cele din tabelul de mai sus.
- Rezultat: **15 ținte**, cu lungimi estimate între 79 și 215 m și intensitate de vârf între +15,5 și +31,1 dB peste fundal. Fișierele sunt copiate în `pitch/img/` (`varna_20261124_chips.png`, `varna_20261124_overview.jpg`, `varna_20261124_targets.geojson`).
  - 8 ținte (T007–T014) sunt grupate în fața portului Varna. Asta e consistent cu un ancoraj. ❓ Nu am o sursă oficială pentru poligonul zonei de ancoraj Varna.
  - T002 (+31 dB, lângă coasta Balcic / Kavarna) are crucea de lobi laterali tipică unui reflector foarte puternic. ❓ Navă sau structură fixă? Neverificat.
- ⚠️ **Lățimile estimate (47–66 m) sunt umflate** de rezoluția radarului (20×22 m) și nu sunt lățimi reale de navă. Lungimile sunt estimări (vezi formula L = √12·σ de mai sus).
- ❓ **Nu există AIS pentru ora scenei**, deci nu putem spune care ținte sunt „întunecate” și nu avem precizie sau recall. Pasul următor: înregistrare AIS la o trecere viitoare (vezi [01](01-sentinel1-date.md) pentru ore).
- ⚠️ Marea avea textură vizibilă (vânt / valuri) în scenă, deci o parte din țintele slabe pot fi alarme false.

## Testare

- `tests/test_ships.py` testează detectorul pe date construite: ținte plantate pe mare simulată. Pe scene reale avem doar rularea de mai sus, fără AIS, deci încă nicio cifră de precizie sau recall. Vezi [intrebari-deschise.md](intrebari-deschise.md).

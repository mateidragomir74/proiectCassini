# 01: Date Sentinel-1 (`s1/catalog.py`, `s1/grd.py`, `aoi.py`)

## Ce face codul

- `catalog.py` caută scene `sentinel-1-grd` pe Microsoft Planetary Computer (MPC), prin STAC (`https://planetarycomputer.microsoft.com/api/stac/v1`). Păstrează doar scenele care acoperă cel puțin 50% din zonă (`min_share=0.5`), cu cea mai nouă prima.
- `grd.py` citește **doar banda VV**, și doar fereastra de pixeli care acoperă zona. Fereastra o găsește inversând punctele de control (GCP) ale scenei, cu o margine de 200 px. Citește la rezoluție redusă, cu media blocurilor de 2×2 pixeli (pixelul GRD are 10 m, iar ținta e 20 m), ridică DN la pătrat ca să obțină intensitatea, apoi reproiectează pe grila UTM cu GCP-urile.
- `aoi.py` definește zona Varna: 27.90–28.90 E, 42.90–43.45 N, în EPSG:32635 (UTM 35N), cu pixel de 20 m.

## De ce funcționează

### Radarul vede nave indiferent de nori și de noapte
- ✅ EMSA operează din aprilie 2007 serviciul CleanSeaNet de detecție de nave și pete de petrol din imagini satelitare, mai ales radar (SAR). **Marea majoritate a imaginilor SAR vin de la Sentinel-1** ([EMSA CleanSeaNet](https://emsa.europa.eu/csn-menu.html), [EMSA: How does SAR detection work](https://www.emsa.europa.eu/earth-observation-products/how-does-sar-detection-work.html)).
- ✅ Literatura descrie SAR ca un instrument eficient pentru monitorizarea navelor zi și noapte, pe orice vreme și pe suprafețe mari ([Bezerra et al. 2023](https://consensus.app/papers/details/w:3a97520b-4ebc-497a-8897-549e63bedec8/?utm_source=claude_code)).

### Specificațiile produsului GRD IW
- ✅ IW GRD High resolution: **rezoluție 20×22 m** (range × azimut), **pixel de 10×10 m**, lățimea benzii acoperite **250 km** ([ESA: Level-1 GRD resolutions](https://sentinel.esa.int/web/sentinel/user-guides/Sentinel-1-sar/resolutions/level-1-ground-range-detected), [ESA: IW mode](https://sentinel.esa.int/web/sentinel/user-guides/sentinel-1-sar/acquisition-modes/interferometric-wide-swath)).
- Pentru cod, asta înseamnă două lucruri:
  - Grila de 20 m e apropiată de rezoluția reală a senzorului (20×22 m). Media pe 2×2 pixeli nu aruncă informație pe care senzorul chiar o are, doar reduce speckle-ul, adică zgomotul granulat tipic imaginilor radar.
  - O navă de 20 m ocupă cam o celulă de rezoluție. Asta explică de ce `min_len_m = 20` e la limita fizică a senzorului.

### Cât de des trece satelitul
- ✅ Sentinel-1C a fost lansat în decembrie 2024 și e operațional. Sentinel-1D a fost lansat pe 4 noiembrie 2025 și înlocuiește Sentinel-1A. 1C și 1D zboară pe aceeași orbită, la 180° unul de altul ([ESA: Sentinel-1D reaches orbit](https://www.esa.int/Applications/Observing_the_Earth/Copernicus/Sentinel-1D_reaches_orbit_on_Ariane_6), [EUSPA](https://www.euspa.europa.eu/newsroom-events/news/sentinel-1d-launch-secure-continuity-europes-earth-observation-services)).
- ✅ Datele Sentinel-1D sunt disponibile utilizatorilor pe CDSE din 17 aprilie 2026 ([CDSE](https://dataspace.copernicus.eu/node/3210)).
- ⚠️ Cu doi sateliți, revizita e de ~6 zile la ecuator și mai deasă la latitudini mai mari ([Copernicus Land](https://land.copernicus.eu/en/feature-articles/sentinel-1d-set-to-secure-the-future-of-europes-radar-constellation)). ESA anunțase configurația finală a constelației pentru a doua jumătate a lui iunie 2026. **N-am confirmat că s-a și întâmplat.**
- ✅ SentiWiki (ESA/Copernicus): ciclu de repetare de 12 zile pentru un satelit, 6 zile exact pentru o pereche. Rutele maritime principale sunt acoperite în 1–3 zile. Datele de lansare: S1A pe 3 apr 2014, S1B pe 25 apr 2016 (oprit din 23 dec 2021, misiune încheiată oficial pe 3 aug 2022), S1C pe 5 dec 2024, S1D pe 4 nov 2025. Sfârșitul operațiunilor S1A era **planificat** pentru sfârșitul lui iunie 2026. Pagina mai dă pentru modul IW 250 km lățime și rezoluție single-look de 5 m × 20 m ([SentiWiki: S1 Mission](https://sentiwiki.copernicus.eu/web/s1-mission)).
- 🧮 **Treceri reale peste Varna, observate pe 2026-11-28** cu `python -m shadowaudit.detect_pass --list --days 30`: **10 scene în 30 de zile**, toate acoperind 100% din zonă, adică ~2,3 treceri pe săptămână. Ritmul e regulat:
  - descendent la ~04:13 UTC: S1D 5 nov, S1C 11 nov, S1D 17 nov, S1C 23 nov;
  - ascendent la ~15:59 UTC: S1C 31 oct, S1D 6 nov, S1C 12 nov, S1D 18 nov, S1C 24 nov (plus S1C 30 oct descendent);
  - deci o trecere la fiecare 6 zile pe fiecare direcție, alternând S1C și S1D, iar fiecare satelit revine după 12 zile.
  - În ultimele 30 de zile n-a apărut **nicio scenă S1A**, ceea ce e consistent cu oprirea planificată din iunie 2026. ⚠️ E o observație din catalogul MPC, nu o confirmare oficială.
- 🧮 **Următoarele treceri estimate** (ultima scenă din același tip + 12 zile; de confirmat cu `--list` după ce apar): S1D 29 nov 2026 ~04:13 UTC, S1D 30 nov ~15:59 UTC, S1C 5 dec ~04:13 UTC, S1C 6 dec ~15:59 UTC. Ora României = UTC + 2.

### Acces la date: MPC
- ✅ API-ul STAC de metadate MPC e deschis, fără cont și fără token. Fișierele de date cer un token SAS, pe care biblioteca `planetary_computer` îl obține automat de la un endpoint public ([MPC: SAS](https://planetarycomputer.microsoft.com/docs/concepts/sas)).
- ⚠️ Colecția `sentinel-1-rtc` are în metadate `requires_account: true`. Pentru `sentinel-1-grd` n-am găsit un astfel de câmp, iar codul merge fără cont, deci în practică e deschisă.
- 🧮 **MPC include scenele Sentinel-1C și 1D și e aproape la zi:** pe 2026-11-28, cea mai nouă scenă peste Varna era din 24 nov (S1C), deci cu 4 zile în urmă. Toate cele 10 scene din ultimele 30 de zile sunt S1C sau S1D.
  - ❓ Câte ore după trecere apare scena pe MPC nu am măsurat. Contează pentru demo (cât așteptăm după înregistrarea AIS).

### De ce doar VV (și nu VH)
- ✅ Polarizarea încrucișată (VH) e folosită în literatură pentru că dă contrast mai bun navă/mare. Combinațiile VV+VH dublează detecția navelor mici față de CFAR clasic ([Shin et al. 2024](https://consensus.app/papers/details/w:5311bf18-17c8-43e0-88e0-f7541ee6a82f/?utm_source=claude_code)). Coerența dintre cele două canale dă peste 80% detecție la nave de peste 60 m ([Pelich et al. 2019](https://consensus.app/papers/details/w:fa388c07-8dc1-497d-9d32-9350288d17bc/?utm_source=claude_code)).
- ❓ **Codul folosește numai VV. N-am găsit în repo motivul.** Dacă juriul întreabă „de ce nu VH?”, trebuie un răspuns: o decizie de timp sau un test făcut.

## Tool-uri

| Ce | Tool | Pe lista CASSINI? |
|---|---|---|
| Imagini Sentinel-1 GRD | Microsoft Planetary Computer (STAC + Azure Blob) | ❌ Nu. Pe listă e **CDSE**, care are aceleași date (vezi [08](08-tool-uri-cassini.md)) |
| Date | Copernicus Sentinel-1 | ✅ da (Copernicus) |
| Biblioteci | `pystac-client`, `planetary-computer`, `rasterio`, `pyproj`, `scipy` | – |

Licență: README-ul are deja mențiunea cerută („contains modified Copernicus Sentinel data, processed by ESA”).

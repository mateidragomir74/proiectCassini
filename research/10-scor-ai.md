## Clientul GFW

Cod: `shadowaudit/risk/gfw.py`, teste: `tests/test_gfw.py` (fără rețea). Cheia (token) se citește din `GFW_API_TOKEN` sau din `.env.local` și nu se scrie nicăieri (nici în cache, nici în erori). Răspunsurile se salvează în `data/gfw/` (în `.gitignore`), un fișier per cerere.

**Ce apelează**
- `GET /v3/vessels/search` (dataset `public-global-vessel-identity:latest`, `where=imo="..."`): toate identitățile raportate de navă (nume, pavilion sau MMSI schimbate dau mai multe `id`-uri GFW). ⚠️ Forma `where` cu `imo` este dedusă: lista de câmpuri `where` conține `imo`, dar documentația nu are un exemplu. Se verifică la primul apel real.
- `GET /v3/events` (seturile `gaps`, `loitering`, `port-visits`, `encounters`), paginat cu `limit`/`offset`/`nextOffset`, maximum 20 de nave per cerere. ✅ [Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events)

**Licență și limite**
- ✅ Datele sunt CC BY-NC 4.0, doar uz necomercial, cu mențiunea „Powered by Global Fishing Watch” ([licență și limite](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits)). Constanta `ATTRIBUTION` din cod.
- ✅ Limite: 50.000 de cereri pe zi și 1.500.000 pe lună; peste limită răspunsul este HTTP 429 (aceeași pagină). Clientul reîncearcă la 429 și 5xx, maximum 5 încercări, și numără cererile (`requests_made`).

**Ce acoperă**
- ✅ Golurile AIS (gap), staționările (loitering) și vizitele în port sunt documentate pentru toate tipurile de nave ([Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events)).
- ✅ Definiția unui gol AIS „probabil intenționat” la GFW: cel puțin 12 ore; începe la cel puțin 50 de mile marine de țărm; în zonă recepția satelit este de peste 10 poziții pe zi; nava are cel puțin 14 poziții satelit în cele 12 ore dinaintea golului ([data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats)). Limită: golurile mai aproape de țărm sunt considerate nesigure de GFW.
- ✅ Tipurile de întâlniri documentate: fishing-carrier, fishing-support, fishing-bunker, fishing-fishing, tanker-fishing, carrier-bunker, support-bunker ([Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events); pagina scrie „support-banker”, probabil o greșeală de tipar).
- ⚠️ Tanker-tanker nu apare în listă. Deducem că transferurile ship-to-ship de petrol între petroliere probabil nu sunt acoperite de setul de întâlniri; de confirmat.
- ✅ Tipurile de navă documentate: carrier, seismic_vessel, passenger, other, support, bunker, gear, cargo, fishing, other_non_fishing, insufficient_data. Nu există valoarea „tanker”.
- ❓ Ce tip primesc petrolierele: de măsurat la primele apeluri reale.
- ❓ Documentația nu dă o dată de început pentru istoricul de evenimente.

**Stare**
- ⚠️ Fixturile din `tests/fixtures/gfw/` sunt construite din exemplele din documentație, nu din apeluri reale (nu există încă token). Navele sunt `SYNTH`, cu IMO care nu trece cifra de control (`shadowaudit/ais/imo.py`).
- ⚠️ Sub-obiectul `gap` nu are exemplu documentat: clientul îl păstrează brut și citește defensiv `intentionalDisabling`, `durationHours`, `distanceKm` (altfel `None`; durata cade pe sfârșit minus început). Fixtura pentru `gap` este presupusă.

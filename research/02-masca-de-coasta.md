# 02: Masca de coastă (`coast.py`)

## Ce face codul

1. Descarcă liniile de coastă (`natural=coastline`) din OpenStreetMap prin Overpass API (`overpass-api.de`), pe zona extinsă cu 0,05° în fiecare direcție.
2. Liniile, împreună cu marginea zonei, taie zona în bucăți (`polygonize`). Bucata care conține punctul cunoscut de mare (`sea_point`, adică 28.60 E, 43.10 N la Varna) e marea. Restul (uscat, insule, lacuri) e mascat.
3. Rezultatul se salvează local, în `cache/<area>/sea_<area>.geojson`, deci Overpass e apelat o singură dată pe zonă.
4. `distance_to_land_m` calculează pentru fiecare pixel de mare distanța până la cel mai apropiat pixel de uscat (transformata de distanță euclidiană).

## De ce e nevoie de ea

- ✅ Detectorul CFAR estimează statistica mării din jurul fiecărui pixel. Uscatul și structurile de pe mal (diguri, cheiuri, macarale) sunt reflectori radar puternici. Dacă intră în fereastră, generează alarme false. EMSA spune explicit că o detecție poate fi o structură, nu o navă, de aceea fiecare detecție are un scor de încredere ([EMSA CleanSeaNet](https://emsa.europa.eu/csn-menu.html)).
- 🧮 `distance_transform_edt × pixel_m` dă distanța euclidiană în metri pe grila de 20 m, cu precizia unui pixel (±20 m). E o operație standard de procesare de imagine (`scipy.ndimage`).
- Distanța e folosită în două locuri: zona-tampon de lângă mal din `ships.py` (vezi [03](03-detectie-cfar.md)) și filtrul „nava e la cel puțin 1000 m de mal” pentru cazurile „no radar return” (vezi [06](06-cross-reference-ais-radar.md)).

## Ce trebuie știut despre sursă

- ✅ Overpass are o politică de utilizare: în jur de 10.000 de cereri pe zi pe instanța publică, iar pentru folosire regulată ghidul spune „împarte la 100”. La depășire primești HTTP 429 ([OSM Wiki: Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API), [OSM help](https://help.openstreetmap.org/questions/52384/very-restrictive-usage-limit-on-the-overpass-api-since-a-while)). Cu un singur apel pe zonă, plus cache, suntem departe de limită.
- ✅ Datele OSM sunt sub licența ODbL, iar codul și README-ul au deja atribuirea („© OpenStreetMap contributors”).
- ❓ **Calitatea liniei de coastă OSM în portul Varna** (diguri noi, cheiuri) nu e verificată. Dacă un dig lipsește din OSM, apare ca „mare”, iar marginile lui pot da ținte false. Zona-tampon de 400 m acoperă parțial problema.
- ❓ **Punctul de mare e fixat de mână.** Pentru zona Constanța, planificată în TODO, trebuie ales unul nou.

## Tool-uri

| Ce | Tool | Pe lista CASSINI? |
|---|---|---|
| Linie de coastă | OpenStreetMap prin Overpass API | ❌ Nu e pe listă, dar e o sursă deschisă standard |
| Geometrie | `shapely`, `rasterio.features.rasterize`, `scipy.ndimage` | – |

Alternativă care n-a fost evaluată: Copernicus Land Monitoring Service are produse de coastă (Coastal Zones). ❓ Nu știm dacă ar fi mai bun decât OSM pentru Varna. Ar conta doar ca argument de „folosim Copernicus”.

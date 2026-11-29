# 06: Cross-reference AIS–radar (`xref.py`, `match_pass.py`)

## Ce face codul (parametri exacți din `MatchSettings`)

1. **Poziția AIS la momentul imaginii.** Dacă există două poziții, înainte și după, la cel mult 30 de minute una de alta (`max_interp_gap_min = 30`), interpolează liniar între ele. Altfel extrapolează din cea mai apropiată poziție cu viteza și cursul ei, dar doar dacă poziția are cel mult 15 minute (`max_extrap_min = 15`).
2. **Unde ar trebui să apară nava pe radar.** Prezice deplasarea în azimut: Δ = −(R/V) · v_radial, cu R/V = 115 s și plafon de 2500 m. Direcția de zbor e 347° pe orbita ascendentă și 193° pe cea descendentă. Satelitul privește spre dreapta.
3. **Potrivire unu-la-unu** cu algoritmul ungar (`scipy.optimize.linear_sum_assignment`), într-o rază de 800 m. Raza crește cu 60 m pentru fiecare minut de extrapolare.
4. **Ce rămâne nepotrivit:**
   - **țintă întunecată:** țintă radar fără navă AIS;
   - **suspect cu AIS oprit:** navă care a tăcut cu 30–360 de minute înainte de trecere și care, cu viteza ei (minimum 5 noduri, ×1,3 marjă), putea ajunge la o țintă întunecată. Potrivirea e tot unu-la-unu, după distanța față de poziția proiectată pe ultimul curs;
   - **fără ecou radar:** navă de cel puțin 80 m, cu poziție AIS de cel mult 5 minute, în mare imaginată, la cel puțin 1000 m de mal, unde radarul nu vede nimic.
   - **poziție contrazisă de radar** (`position_contradictions`, semnalul `ais_position_contradicted`, +30 puncte în `events.py`): o navă „fără ecou radar” pentru care există o țintă întunecată de mărime compatibilă la cel mult 20 km (`spoof_max_km = 20.0`). Mărimea e compatibilă dacă diferența de lungime e cel mult max(40 m, 25% din lungimea declarată) (`spoof_len_tol_m = 40.0`, `spoof_len_tol_frac = 0.25`). Potrivirea e unu-la-unu (algoritmul ungar, după distanță). O țintă deja explicată de un suspect cu AIS oprit nu poate fi revendicată. Ținta revendicată nu mai primește alertă separată de „țintă neidentificată”, ci intră în alerta navei. Semnalul e anulat într-o zonă de interferență GNSS (`ZONE_TYPES` din `interference.py`), dar nu contribuie la formarea zonei (`SEED_TYPES`): trei nave cu poziții contrazise nu fac singure o zonă de bruiaj.

## De ce funcționează

### Metoda în ansamblu
- ✅ **EMSA face asta operațional:** detecțiile de nave din SAR și din imagini optice sunt corelate cu datele raportate (în principal AIS terestru și satelitar). Fiecare detecție e etichetată „correlated” sau „not correlated”, cu scor de încredere 1–100 și lungime și lățime estimate ([EMSA CleanSeaNet](https://emsa.europa.eu/csn-menu.html)).
- ✅ În literatură, integrarea Sentinel-1 cu AIS (asociere punct-la-punct și punct-la-linie) evidențiază golurile AIS suspecte și navele care nu-și transmit poziția ([Galdelli et al. 2021](https://consensus.app/papers/details/w:cb5e8e12-046f-42dc-914d-6cd141d6fbaf/?utm_source=claude_code)).
- ✅ Detecțiile SAR fără poziție AIS corespunzătoare indică exact complementaritatea dintre SAR și sistemele cooperative, utilă pentru detecția navelor întunecate ([Pelich et al. 2019](https://consensus.app/papers/details/w:fa388c07-8dc1-497d-9d32-9350288d17bc/?utm_source=claude_code)).

### Deplasarea în azimut („nava pe lângă siaj”)
- ✅ O potrivire corectă SAR–AIS cere compensarea decalajului în azimut, care depinde de viteza navei. Procedurile standard interpolează ruta AIS ca să afle viteza la momentul imaginii, exact ca în codul nostru. Precizia e limitată de erorile de interpolare ([Graziano et al. 2019](https://consensus.app/papers/details/w:08dc4157-eb52-4b39-bf3d-96c506c860b9/?utm_source=claude_code)). Același principiu, viteza radială din traiectoria AIS ca să corectezi poziția pe imagine, apare și la [Lv et al. 2021](https://consensus.app/papers/details/w:d837543f-ac55-4123-bf80-234afe3c1eff/?utm_source=claude_code).
- 🧮 **R/V = 115 s.**
  - Sentinel-1 zboară la ~693 km altitudine, iar modul IW are unghiuri de incidență între ~29° și ~46°. Asta dă o distanță oblică R de ~800–1000 km.
  - Viteza orbitală la 693 km e √(GM/r) = √(398600 / 7071) ≈ 7,5 km/s.
  - R/V iese deci ~105–133 s, iar 115 s e în interval.
  - Exemplu: o navă cu 10 noduri (5,1 m/s) care merge direct spre radar e deplasată cu ~590 m. Fără corecție, ar ieși adesea din raza de 800 m.
  - ⚠️ Altitudinea de 693 km și intervalul de incidență 29–46° le-am luat din specificațiile ESA pentru IW. Valoarea exactă a lui R variază pe lățimea benzii, așa că o versiune mai bună ar calcula R din metadatele scenei.
- 🧮 **Direcțiile de zbor 347° și 193°.** Orbita heliosincronă a Sentinel-1 are o înclinație de ~98,18°.
  - La 43,2° N, azimutul în spațiul inerțial e asin(cos 98,18° / cos 43,2°) ≈ −11,3°.
  - Cu rotația Pământului (0,34 km/s spre est la această latitudine) față de viteza la sol a satelitului (~6,8 km/s), rezultă ≈ **346°** pe ascendent și ≈ **194°** pe descendent.
  - Valorile din cod (347° și 193°) sunt la ~1° de calcul, deci corecte pentru Varna. ❓ Pentru zone mult mai la nord sau mai la sud, valoarea trebuie recalculată.

### Algoritmul ungar
- ✅ `linear_sum_assignment` rezolvă optim problema de atribuire. Nicio țintă radar nu primește două nave AIS și nicio navă nu primește două ținte. Asta contează în zonele aglomerate (rada portului), unde o potrivire „cel mai apropiat vecin” ar lega două nave de aceeași țintă. Literatura recentă folosește tot o optimizare globală (algoritmul JVC) pentru asociere în scene dense ([Li et al. 2025](https://consensus.app/papers/details/w:3ba96fdc-1c85-4d4d-82f3-525399311df8/?utm_source=claude_code)).
- ✅ Cât de bine se poate face: un studiu din 2025 raportează 91% acuratețe de asociere SAR–AIS și 74% rată de asociere ([Li et al. 2025](https://consensus.app/papers/details/w:3ba96fdc-1c85-4d4d-82f3-525399311df8/?utm_source=claude_code)). Cu viteza navei estimată din SAR, distanța raport AIS–detecție scade sub 150 m ([Graziano et al. 2019](https://consensus.app/papers/details/w:08dc4157-eb52-4b39-bf3d-96c506c860b9/?utm_source=claude_code)).

### Cele patru categorii de anomalii

| Categorie | Ce susține ideea | Ce NU dovedește |
|---|---|---|
| Țintă întunecată | ✅ EMSA etichetează exact „uncorrelated” | ⚠️ Nu toate țintele întunecate sunt nave care se ascund: structuri fixe, nave fără obligație AIS, recepție AIS slabă. EMSA spune explicit că o detecție „uncorrelated” poate fi lângă o navă AIS fără să fie aceeași ([EMSA FAQ](https://emsa.europa.eu/copernicus-faq/373-faq-cms-added-value/3642-the-system-reports-an-uncorrelated-vessel-but-when-the-ais-layer-is-superimposed-there-is-a-reporting-vessel-next-to-it-is-this-the-same-vessel.html)). Studiul Global Fishing Watch notează și el că multe nave „netrackuite” se datorează acoperirii slabe, nu doar opririi intenționate ([Yale e360](https://e360.yale.edu/digest/dark-fishing-vessels-asia)) |
| AIS oprit înainte de trecere | ✅ Golurile AIS lângă zone sensibile sunt indicatorul folosit de Galdelli et al. 2021 și de Global Fishing Watch. Welch et al. 2022 au găsit peste 55.000 de dezactivări intenționate suspectate, concentrate lângă granițele ZEE ([UCSC](https://news.ucsc.edu/2022/11/unseen-fishing.html)) | ⚠️ Faptul că nava *putea* ajunge la țintă nu înseamnă că *e* ținta. Codul raportează și `other_dark_targets_in_reach`, adică câte alte ținte erau în rază. Asta e corect și trebuie afișat |
| Fără ecou radar | ✅ AIS-ul raportează poziția din GNSS-ul navei, deci un GNSS bruiat sau falsificat, ori un AIS falsificat, dă o poziție unde nu e nimic. Kpler descrie tocmai distincția dintre spoofing-ul AIS și interferența GNSS ([Kpler](https://www.kpler.com/whitepapers/false-positions-at-sea-distinguishing-ais-spoofing-from-gnss-interference)) | ⚠️ Cauzele benigne: trecerea radarului imediat după ce nava a ieșit din imagine, o navă mică sau o mare agitată. Filtrele (≥ 80 m, poziție ≤ 5 min, ≥ 1 km de mal, în mare imaginată) le reduc, dar nu le elimină |
| Poziție contrazisă de radar | ✅ Metoda din cazurile reale din Marea Neagră: navele lipseau din imaginile Sentinel-1 la pozițiile AIS transmise (vezi `07-problema-si-piata.md`). ❓ Pasul următor e ipoteza noastră, fără sursă: o țintă fără AIS, de aceeași mărime, în apropiere, e candidatul pentru poziția reală | ⚠️ În acele cazuri poziția reală era la ~400 de mile, nu la câțiva kilometri, și a fost găsită cu imagini optice, nu cu Sentinel-1. Regula prinde doar decalaje locale (≤ 20 km). ⚠️ Lungimea estimată din radar e zgomotoasă: aceeași navă sintetică de 183 m a ieșit 215 m și 96 m pe două treceri, deci „compatibil” e un indiciu, nu o identificare. ❓ Pragurile de 20 km, 40 m / 25% și cele 30 de puncte sunt alegerea noastră, fără sursă; trebuie calibrate pe date reale. Pe cele 4 treceri demo regula nu leagă nicio navă existentă (cea mai apropiată pereche: SYNTH CARGO 1111-25 și T015, la 26,8 km). Singurul caz e SYNTH TANKER 77, inventat, din colecția PocketBase `vessels` (`shadowaudit/pb_spoof_case.py`) |

## Tool-uri

| Ce | Tool | Pe lista CASSINI? |
|---|---|---|
| Potrivire | `scipy.optimize.linear_sum_assignment` | – |
| Proiecții | `pyproj` | – |
| Date de intrare | targets.geojson (Sentinel-1) + AIS (aisstream sau sintetic) | Sentinel-1 ✅ / aisstream ❌ |

## Ce lipsește pentru o cifră de validare

❓ Încă nu există niciun `xref.json` pe AIS **real** (local nu există `runs/` sau `data/`). Fără asta nu putem spune „X% din ținte se potrivesc cu AIS” la pitch. TODO: înregistrarea AIS peste Varna în timpul unei treceri Sentinel-1.

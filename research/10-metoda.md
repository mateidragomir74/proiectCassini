## Metoda: scor de risc învățat din lista de sancțiuni UE

Cod: `shadowaudit/risk/features.py`, `dataset.py`, `model.py`, `evaluate.py`, `train.py`, `score.py`, `probe.py`. Teste: `tests/test_risk_features.py`, `test_risk_model.py`, `test_risk_dataset.py`, `test_risk_train.py` (date sintetice, fără rețea). Clientul GFW este descris mai sus (`shadowaudit/risk/gfw.py`).

### Ideea

- 🧮 Exemplele pozitive sunt navele listate de UE în Anexa XLII la Regulamentul 833/2014 (sursa listei: `research/10-lista-sanctiuni.md`, fișierul `data/sanctions/eu_vessels.csv`). Exemplele de comparație sunt nave văzute în Marea Neagră în aceeași perioadă și care nu apar deloc în listă.
- 🧮 Trăsăturile descriu comportamentul fiecărei nave din evenimentele Global Fishing Watch (GFW), numai dinainte de data listării.
- 🧮 Întrebarea pentru pitch: din navele sancționate după o dată X, câte erau în scorurile noastre de sus înainte de sancțiune, și cu câte săptămâni înainte.
- ❓ Pozitivele sunt luate numai din lista UE. Nu am verificat dacă aceleași nave fuseseră deja listate de SUA sau Marea Britanie. Dacă da, „avertizarea timpurie” față de UE poate reflecta doar întârzierea UE. De discutat cu mentorul.

### Data limită (cutoff) și regula „fără viitor”

- 🧮 Fiecare navă are o singură dată limită. Pozitive: `oj_date` (data publicării în Jurnalul Oficial) a actului care a listat-o prima dată, adică cea mai devreme dintre cele două date publice. Dacă nava apare în mai multe pachete, se ia cea mai mică `oj_date` (`dataset.listings`).
- ❓ Data limită este ora 00:00 UTC a zilei `oj_date` (`features.as_instant`). Nimic din ziua publicării nu intră. Alegere provizorie, de discutat cu mentorul.
- 🧮 Navele de comparație primesc data limită a cohortei (pachetului) la care sunt atribuite. Data cohortei = cea mai mică dată limită a pozitivelor din acel pachet (`dataset.cohorts`).
- ❓ Dacă rândurile unui pachet au date `oj_date` diferite, cohorta folosește cea mai mică. Alegere provizorie, de discutat cu mentorul.
- 🧮 Fereastra: se folosesc numai evenimentele cu `end <= cutoff` și `start >= cutoff - window` (`features.window_events`). Un eveniment care traversează data limită este eliminat complet, pentru că durata lui conține viitorul.
- ❓ `DEFAULT_WINDOW_DAYS = 180` (fereastra de 180 de zile). Alegere provizorie, de discutat cu mentorul.
- 🧮 Istoricul de identitate (nume, pavilion, MMSI) numără numai înregistrările cu `first_seen <= cutoff`.
- 🧮 „Zile de AIS” (`ais_days`) = reuniunea (nu suma) intervalelor de transmisie ale identităților, intersectată cu fereastra și tăiată la data limită (`features.ais_days`).
- ⚠️ Intervalul de transmisie al unei identități (`transmissionDateFrom`…`To`) nu înseamnă AIS continuu. Golurile din interior nu scad `ais_days`, deci valoarea este o limită de sus. Pragul de 30 de zile va respinge rar o navă. 🧮 În pachetul 14 (2026-11-28), 33 din 37 de nave au `ais_days = 180` (fereastra întreagă).
- 🧮 A doua bază, mai cinstită: `event_days` = numărul de zile (UTC) în care începe sau se termină un eveniment folosit (`features.event_days`). Apare în explicație lângă `ais_days`. Nu normalizează nimic. ⚠️ Subestimează: o zi pe mare fără niciun eveniment are totuși AIS.
- ⚠️ Raportul 4Wings dă ore de prezență pe navă, dar numai în dreptunghi și numai în perioadele cerute, deci nu poate înlocui `ais_days` (care privește toată lumea). Ar cere un raport per navă; nu l-am făcut.
- 🧮 GFW întoarce orice eveniment care se suprapune cu intervalul cerut (măsurat pe 2026-11-28: 22 din 3.426 de evenimente salvate se terminau după interval; vezi secțiunea despre client). Regulă fixă în `dataset.py`: cererea se termină la data limită (⚠️ GFW nu spune dacă ziua de sfârșit este inclusă, dar `keep_window` taie oricum la 00:00 UTC), perioadele pentru găsirea comparațiilor se termină cu o zi înainte, iar `keep_window` șterge înainte de salvare orice eveniment care se termină după data limită sau începe înainte de începutul ferestrei. Testul `test_nothing_after_the_cutoff_is_requested_or_stored`. ⚠️ Regula privește fișierele setului; cache-ul brut din `data/gfw/` păstrează răspunsurile GFW așa cum au venit.
- 🧮 Garanție în cod: `features.build` ridică `FutureDataError` dacă primește un eveniment care se termină după data de referință, cu excepția cazului în care evenimentele au trecut prin `features.window_events` pentru aceeași dată și aceeași fereastră. `build` întoarce lista `event_ids` folosite. Testul `test_every_used_event_is_inside_window_before_cutoff` verifică fiecare id față de data limită.

### Regiunea

- ❓ Dreptunghiul `REGION_BBOX = (27.0, 40.9, 42.0, 47.4)` (lon 27,0–42,0 E, lat 40,9–47,4 N; Marea Neagră cu Marea Azov) definește regiunea, la fel pentru pozitive și pentru comparații (`features.in_region`). Alegere provizorie, de discutat cu mentorul. Dreptunghiul prinde și puțin uscat și gura Bosforului.
- 🧮 O navă intră în set numai dacă are cel puțin un eveniment în regiune în fereastră (pozitive și comparații). Altfel modelul ar învăța geografia, nu comportamentul.
- 🧮 Trăsăturile „în regiune” folosesc numai evenimentele din dreptunghi. Trăsăturile „în lume” (`*_world*`) folosesc toate evenimentele aceleiași nave din aceeași fereastră, oriunde (vezi Trăsăturile).
- ⚠️ Comparațiile sunt găsite prin prezența AIS în dreptunghi (raport 4Wings), nu printr-un eveniment. O comparație găsită așa poate să nu aibă niciun eveniment în regiune; atunci cade la aceeași regulă ca pozitivele. 🧮 În pachetul 14: 15 din 18 comparații au eveniment în regiune (2026-11-28).

### Navele de comparație

- 🧮 „Nelistată” înseamnă că IMO-ul nu apare deloc în CSV: niciun pachet, nici unul ulterior, nici o navă delistată (`dataset.listed_imos`). Testul `test_build_controls_never_listed_and_one_cohort`.
- 🧮 Cum le găsim (`dataset.build`): pentru fiecare cohortă, 4 perioade scurte (`DEFAULT_PERIODS = 4`, câte cel mult `DEFAULT_PERIOD_DAYS = 7` zile) împărțite egal în cele 180 de zile dinaintea datei limită (`discovery_periods`). Pentru fiecare perioadă, un raport 4Wings dă navele prezente în dreptunghi, cu IMO și tip. Păstrăm navele cu IMO valid (`imo.is_valid`), care nu apar deloc în CSV, nefolosite deja de o cohortă anterioară și cu tipul permis.
- ⚠️ Eșantionarea favorizează navele care vin des în Marea Neagră: o navă prezentă 3 zile pe an are șanse mici să cadă într-una din cele 4 perioade. Comparațiile sunt deci mai „locale” decât navele listate.
- 🧮 Tipurile permise se măsoară pe toate navele listate găsite în GFW: cele mai frecvente tipuri care acoperă cel puțin 90 % (`DEFAULT_TYPE_COVERAGE = 0.90`, `measure_types`), cu tipul din anul datei limită. Pe 2026-11-28 (687 de nave): `OTHER_NON_FISHING` 620, `CARGO` 62, `BUNKER` 5. `OTHER_NON_FISHING` singur acoperă 620/687 = 90,2 %, deci peste pragul de 90 % la limită, deci tipul permis este doar `OTHER_NON_FISHING`. Votează doar identitățile active în anul datei limită (`gfw.vessel_type`). Numerele sunt scrise în manifest (`type_counts_listed`). `--allowed-types` le poate înlocui.
- ⚠️ Același filtru de tip se aplică și pozitivelor, ca să nu poată învăța modelul tipul navei. Costul: în pachetul 14 cad 8 din 27 de nave listate (`CARGO` sau `BUNKER`). ❓ Păstrăm doar `OTHER_NON_FISHING` sau adăugăm `CARGO`? De discutat cu mentorul.
- 🧮 Comparațiile trec prin același drum ca pozitivele: `search_imo` (toate identitățile), apoi evenimentele tuturor identităților. Altfel numărul de identități ar separa clasele artificial.
- ❓ `DEFAULT_CONTROLS_PER_POSITIVE = 3`: 3 comparații pentru fiecare pozitiv care are eveniment în regiune în cohorta lui, eșantionate cu `seed = 0` (amestecare `random.Random(f"{seed}:{pachet}")`). Provizoriu, limitat de timp; parametru `--controls-per-positive`.
- 🧮 Fiecare comparație este atribuită unei singure cohorte (cohortele se parcurg în ordinea datelor).
- ⚠️ „Nesancționată” nu înseamnă „curată”. Este o problemă pozitiv-neetichetat (positive-unlabeled): printre comparații pot fi nave din flota din umbră pe care UE nu le-a listat încă. Precizia măsurată este deci o limită de jos. ✅ [Elkan și Noto, KDD 2008](https://doi.org/10.1145/1401890.1401920) descriu cadrul pozitiv-neetichetat.

### Împărțirea antrenare/test

- ❓ `DEFAULT_SPLIT = 2026-01-01` (`train.py`, `--split-date`): cohortele cu data limită înainte de 2026 sunt antrenare, cele din 2026 sunt test. Alegere provizorie, de discutat cu mentorul.
- 🧮 O navă apare într-o singură parte (verificare `AssertionError` în `train.prepare`, test `test_split_is_disjoint_and_in_time`).
- 🧮 Scalarea, modelul, calibrarea scorului și pragul se potrivesc numai pe antrenare. Testul `test_changing_test_data_does_not_change_fitted_parts` schimbă datele de test și verifică că modelul salvat rămâne identic.

### Date insuficiente

- ❓ `DEFAULT_MIN_AIS_DAYS = 30`. O navă cu mai puțin de 30 de zile de AIS în fereastră, sau negăsită în GFW, primește starea „date insuficiente” (`insufficient_data` / `not_found`), niciodată un scor mic. Alegere provizorie, de discutat cu mentorul.
- 🧮 Aceste nave sunt excluse din antrenare și numărate separat în fiecare raport (`report.json` → `funnel`, `insufficient_data`). Testul `test_insufficient_data_never_gets_a_score`.
- 🧮 Raportul dă numărul de nave la fiecare etapă: listate → IMO valid → găsite în GFW → tip permis → în regiune în fereastră → date suficiente → antrenare/test. Manifestul setului păstrează primele etape (`funnel_positives`) și, pentru comparații, fiecare filtru pe cohortă (`funnel_controls_per_cohort`).

### Trăsăturile

Toate se calculează în fereastra dinaintea datei limită (`features.build`):

- 🧮 În regiune: `n_gaps`, `gap_hours` (suma), `n_gaps_intentional` (`Event.intentional` adevărat), `max_gap_hours`, `n_loitering`, `loitering_hours`, `n_encounters`, `n_port_visits`, `n_port_visits_ru` (pavilionul portului `RUS`), `share_port_visits_ru`.
- 🧮 În lume, aceleași nave, aceeași fereastră: `n_gaps_world`, `gap_hours_world`, `n_loitering_world`, `loitering_hours_world`, `n_port_visits_world`, `n_port_visits_ru_world` (porturi cu pavilion rusesc oriunde).
- 🧮 De ce în lume: GFW marchează un gol AIS numai dacă durează cel puțin 12 ore și începe la cel puțin 50 de mile marine de țărm (vezi Limite). În dreptunghi nu a apărut niciun gol: 0 la 19 nave din sondaj și 0 la 37 de nave din pachetul 14 (2026-11-28). În lume, cele 19 nave listate din pachetul 14 au 3 goluri în 180 de zile, iar cele 18 comparații 1.
- 🧮 Identitate (până la data limită): `n_identities`, `n_flags`, `n_names`. Baze: `ais_days`, `event_days`.
- 🧮 Modelul primește rate la 30 de zile de AIS (`gaps_per30`, `gaps_world_per30` etc.), plus `max_gap_hours`, `share_port_visits_ru` și numerele de identități (lista `MODEL_FEATURES`). Explicația folosește valorile brute. `ais_days` nu intră în model; este baza și normalizatorul.
- 🧮 `encounters_per30` nu intră în model: GFW nu a dat nicio întâlnire pentru navele listate (vezi secțiunea despre client), iar setul nu mai descarcă întâlnirile.
- 🧮 O coloană cu aceeași valoare pentru toate navele din antrenare este scoasă la potrivire (`train.drop_constant`) și listată în raport (`features_dropped_zero_variance`). Pe datele reale ne așteptăm să cadă coloanele de goluri în regiune. Coloana referinței rămâne mereu.
- 🧮 `event_ids` conține toate evenimentele folosite (în regiune și în lume); `n_events_in_region` numără doar pe cele din regiune și decide intrarea în set.
- 🧮 Trăsăturile radar (`ais_no_radar_return` din `shadowaudit/xref.py`) nu sunt incluse. Avem treceri Sentinel-1 procesate doar pentru 4 zile deasupra Varnei, cu AIS sintetic, deci nu există nimic real de atașat. Ieșirea are `radar_passes = 0` ca loc pregătit.

### Modelul

- 🧮 Referință (baseline): ordonare numai după golurile AIS din lume la 30 de zile (`gaps_world_per30`). Golurile din regiune ar fi zero pentru toate navele.
- 🧮 Modelul principal: regresie logistică pe trăsături standardizate, după `log1p` pe numere și ore, `class_weight="balanced"`, L2, `random_state = 0` (`model.fit`).
- ❓ `DEFAULT_C = 1.0`. Alegere provizorie, de discutat cu mentorul.
- 🧮 `HistGradientBoostingClassifier` este doar comparație, pe o împărțire de validare din antrenare. Modelul salvat rămâne logistic: boosting nu se poate salva fără pickle și nu are coeficienți de explicat.
- 🧮 Modelul se salvează ca JSON (`runs/risk/model.json`): coeficienți, media și abaterea scalării, numele trăsăturilor, distribuția comparațiilor din antrenare, parametri, date, numere. Fără pickle.

- ❓ Validarea pentru comparație folosește 25 % din antrenare (`val_fraction = 0.25`), iar boosting ar „câștiga clar” doar cu `BOOSTING_MARGIN = 0.05` peste logistică. Alegeri provizorii, de discutat cu mentorul.

### Scorul 0–100 (calibrarea)

- 🧮 Scorul este percentila valorii de decizie a navei în distribuția comparațiilor din antrenare (`model.percentile_score`). Scor 90 = mai suspectă decât 90 % dintre navele de comparație din antrenare.
- ⚠️ Nu este probabilitatea de a fi sancționată.
- ❓ Pragul de alertă este `DEFAULT_THRESHOLD_SCORE = 90` (10 % dintre comparațiile din antrenare sunt peste el), fixat din antrenare. Cuvintele de nivel (`level_words`: 95, 90, 75) sunt și ele provizorii. De discutat cu mentorul.
- 🧮 Explicația per navă: contribuția fiecărei trăsături = coeficient × valoare standardizată. Se afișează primele 3 contribuții pozitive în cuvinte, cu valoarea brută (de exemplu „7 AIS gaps, 310 h in total, in 180 days”), plus baza: zile AIS, evenimente folosite, treceri radar (0).

### Evaluarea

- ✅ Raportăm PR-AUC (average precision) și precizie/recall la k, nu acuratețea. Cu puține pozitive, acuratețea răsplătește „nimeni nu e suspect”; graficul precizie-recall este mai informativ pe date dezechilibrate ([Saito și Rehmsmeier, PLoS ONE 2015](https://doi.org/10.1371/journal.pone.0118432)). Definiția average precision: [scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html).
- 🧮 k = 10, 25, 50 și k = numărul de pozitive din test, pentru model și referință, pe test, plus aceleași pe antrenare doar ca reper (`evaluate.metrics`).
- 🧮 Interval bootstrap de 95 % pentru PR-AUC pe test, prin reeșantionarea navelor, pentru că n este mic.
- ❓ `N_BOOT = 1000` reeșantionări. Alegere provizorie.
- 🧮 Avertizare timpurie: fiecare pozitiv din test este punctat la T-0, T-1, T-2, T-4, T-8, T-12, T-26 săptămâni înainte de data limită, de fiecare dată numai cu cele 180 de zile dinainte. Pragul este cel fixat din antrenare. Comparațiile din aceeași cohortă sunt punctate la aceeași dată, pentru rang (`evaluate.early_warning`). Ieșirea: câte pozitive sunt peste prag la data limită, cea mai timpurie dată la care fiecare era deja peste prag, mediana și distribuția; la fel pentru referință.
- ❓ „Cea mai timpurie dată peste prag” nu cere continuitate până la data limită; raportul dă separat și varianta continuă (`contiguous_weeks_above`). De ales cu mentorul care se spune în pitch.
- 🧮 Setul stochează evenimentele o singură dată per navă, pentru intervalul cel mai lung necesar (data limită − 26 săptămâni − 180 de zile … data limită), deci avertizarea timpurie nu cere cereri GFW în plus.
- ❓ Datele de avertizare (`DEFAULT_OFFSETS_WEEKS = (0, 1, 2, 4, 8, 12, 26)`, deci `DEFAULT_LOOKBACK_WEEKS = 26`) sunt alegeri provizorii, de discutat cu mentorul.
- 🧮 La fiecare dată de avertizare se aplică aceeași regulă de intrare ca la antrenare: cel puțin un eveniment în regiune, apoi cel puțin `min_ais_days` zile de AIS. O navă care nu trece este raportată (`not_in_region` / `insufficient_data`) și nu intră în rang.
- 🧮 Verificare de scurgere (leakage): dacă PR-AUC pe test > 0,95 sau o singură trăsătură separă clasele aproape perfect (AUC > 0,98), `train` scrie „POSSIBLE LEAKAGE, STOP AND INSPECT” și iese cu codul 3. Testul `test_planted_leak_exits_3`.

### Pașii (au nevoie de token)

- 🧮 `python -m shadowaudit.risk.probe --n 20`: verificare înainte de descărcarea completă (câte nave se găsesc, ce `shiptype` au, câte evenimente pe tip, câte au eveniment în regiune, câte cereri). Scrie `runs/risk/probe.json`.
- 🧮 `python -m shadowaudit.risk.dataset --max-requests 20000`: descarcă setul în `data/gfw/dataset/` (în `.gitignore`); limita GFW este 50.000 pe zi. `--packages 14th` construiește o singură cohortă. Evenimentele se cer pentru mai multe nave odată (o cerere per set de evenimente per grup de cel mult 20 de id-uri), grupate după data limită exactă. Fiecare navă terminată se scrie imediat în `vessels/<rol>_<imo>.json`; o a doua rulare le sare. Bugetul se verifică înainte de fiecare grup și poate fi depășit cu câteva cereri. Linie de progres la fiecare 50 de nave.
- 🧮 `python -m shadowaudit.risk.train` și `python -m shadowaudit.risk.score --imo <IMO>`. Fără set pe disc, `train` spune ce lipsește și iese cu codul 2.
- 🧮 `probe.py` a rulat pe API-ul real (20 de nave, `runs/risk/probe.json`). `dataset.py` a rulat pe API-ul real pentru un singur pachet (2026-11-28, vezi Rezultate). Testele rămân offline, cu un client fals.

### Limite

- ✅ Golurile AIS „probabil intenționate” din GFW cer cel puțin 12 ore și un început la cel puțin 50 de mile marine de țărm ([data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats)). Lângă Varna ele nu pot apărea.
- 🧮 În dreptunghiul Mării Negre nu a apărut niciun gol AIS (19 nave din sondaj, 2019 până la data limită; 37 de nave din pachetul 14, 180 de zile; 2026-11-28). De aici trăsăturile în lume.
- ⚠️ 0 întâlniri GFW pentru 29 de nave listate (vezi secțiunea despre clientul GFW): indiciu că transferurile ship-to-ship dintre petroliere lipsesc din setul de întâlniri, nu o dovadă.
- 🧮 Trăsăturile radar nu sunt incluse (motivul este mai sus).
- ⚠️ Problema pozitiv-neetichetat: precizia este o limită de jos.
- ❓ Lista UE poate veni după listările SUA/UK; nu am verificat.
- ⚠️ Datele GFW sunt CC BY-NC 4.0, doar uz necomercial; rapoartele poartă „Powered by Global Fishing Watch”.

### Rezultate

- ❓ Nu există încă rezultate ale modelului pe date reale: antrenarea pe date reale nu a rulat. Testele rulează pe nave sintetice (`SYNTH`, IMO care nu trece cifra de control) și numerele lor nu spun nimic despre nave reale.
- 🧮 Descărcare de probă, un singur pachet (14, data limită 2024-06-24), 2026-11-28, `data/gfw/dataset_smoke/`: 27 listate → 27 IMO valide → 27 găsite în GFW → 19 cu tip permis → 6 cu eveniment în regiune. Comparații: 15.254 de rânduri în 4 rapoarte 4Wings, 3.900 de IMO-uri valide, 3.718 nelistate, 1.025 cu tip permis; 18 alese (3 × 6), 15 cu eveniment în regiune. 46 de cereri, 49 s (căutările navelor listate erau deja în cache).
- 🧮 Aceeași probă, 180 de zile înainte de data limită. Pozitive (19): în lume 219 vizite în port, 120 de staționări, 3 goluri; în regiune 20 de vizite, 6 staționări, 0 goluri. Comparații (18): în lume 286 de vizite, 121 de staționări, 1 gol; în regiune 102 vizite, 73 de staționări, 0 goluri. O navă listată are `insufficient_data` (sub 30 de zile de AIS).

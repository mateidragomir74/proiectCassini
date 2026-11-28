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
- ⚠️ Intervalul de transmisie al unei identități (`transmissionDateFrom`…`To`) nu înseamnă AIS continuu. Golurile din interior nu scad `ais_days`, deci valoarea este o limită de sus. Pragul de 30 de zile va respinge rar o navă.
- 🧮 Garanție în cod: `features.build` ridică `FutureDataError` dacă primește un eveniment care se termină după data de referință, cu excepția cazului în care evenimentele au trecut prin `features.window_events` pentru aceeași dată și aceeași fereastră. `build` întoarce lista `event_ids` folosite. Testul `test_every_used_event_is_inside_window_before_cutoff` verifică fiecare id față de data limită.

### Regiunea

- ❓ Numai evenimentele din dreptunghiul `REGION_BBOX = (27.0, 40.9, 42.0, 47.4)` (lon 27,0–42,0 E, lat 40,9–47,4 N; Marea Neagră cu Marea Azov) contează, la fel pentru pozitive și pentru comparații (`features.in_region`). Alegere provizorie, de discutat cu mentorul. Dreptunghiul prinde și puțin uscat și gura Bosforului.
- 🧮 O navă intră în set numai dacă are cel puțin un eveniment în regiune în fereastră (și pozitivele). Altfel modelul ar învăța geografia, nu comportamentul.
- ⚠️ Comparațiile sunt găsite prin vizite în port din regiune (`DISCOVERY_KINDS = ("port_visit",)`), deci au mereu un eveniment în regiune. Un pozitiv poate intra și cu un singur gol AIS în regiune. Asimetrie mică, de urmărit.
- ❓ Descoperirea prin vizite în port (nu prin goluri AIS) este aleasă ca să nu facem din fiecare comparație o navă cu goluri. Alegere provizorie, de discutat cu mentorul.

### Navele de comparație

- 🧮 „Nelistată” înseamnă că IMO-ul nu apare deloc în CSV: niciun pachet, nici unul ulterior, nici o navă delistată (`dataset.listed_imos`). Testul `test_build_controls_never_listed_and_one_cohort`.
- 🧮 Comparațiile sunt potrivite pe tipul de navă GFW (`shiptype`). Tipurile permise sunt un parametru (`allowed_types`), pentru că nu știm încă ce tip primesc petrolierele în GFW. `probe.py` măsoară asta.
- 🧮 Comparațiile trec prin același drum ca pozitivele: `search_imo` (toate identitățile), apoi evenimentele tuturor identităților. Altfel numărul de identități ar separa clasele artificial.
- ❓ `DEFAULT_CONTROLS_PER_POSITIVE = 10` (maximum 10 comparații per pozitiv, eșantionate cu `seed = 0`). Alegere provizorie, de discutat cu mentorul.
- 🧮 Fiecare comparație este atribuită unei singure cohorte (prima cohortă în ordinea datelor în care apare).
- ⚠️ „Nesancționată” nu înseamnă „curată”. Este o problemă pozitiv-neetichetat (positive-unlabeled): printre comparații pot fi nave din flota din umbră pe care UE nu le-a listat încă. Precizia măsurată este deci o limită de jos. ✅ [Elkan și Noto, KDD 2008](https://doi.org/10.1145/1401890.1401920) descriu cadrul pozitiv-neetichetat.

### Împărțirea antrenare/test

- ❓ `DEFAULT_SPLIT = 2026-01-01` (`train.py`, `--split-date`): cohortele cu data limită înainte de 2026 sunt antrenare, cele din 2026 sunt test. Alegere provizorie, de discutat cu mentorul.
- 🧮 O navă apare într-o singură parte (verificare `AssertionError` în `train.prepare`, test `test_split_is_disjoint_and_in_time`).
- 🧮 Scalarea, modelul, calibrarea scorului și pragul se potrivesc numai pe antrenare. Testul `test_changing_test_data_does_not_change_fitted_parts` schimbă datele de test și verifică că modelul salvat rămâne identic.

### Date insuficiente

- ❓ `DEFAULT_MIN_AIS_DAYS = 30`. O navă cu mai puțin de 30 de zile de AIS în fereastră, sau negăsită în GFW, primește starea „date insuficiente” (`insufficient_data` / `not_found`), niciodată un scor mic. Alegere provizorie, de discutat cu mentorul.
- 🧮 Aceste nave sunt excluse din antrenare și numărate separat în fiecare raport (`report.json` → `funnel`, `insufficient_data`). Testul `test_insufficient_data_never_gets_a_score`.
- 🧮 Raportul dă numărul de nave la fiecare etapă: listate → IMO valid → găsite în GFW → tip permis → în regiune în fereastră → date suficiente → antrenare/test.

### Trăsăturile

Toate se calculează în fereastră, numai în regiune (`features.build`):

- 🧮 `n_gaps`, `gap_hours` (suma), `n_gaps_intentional` (`Event.intentional` adevărat), `max_gap_hours`, `n_loitering`, `loitering_hours`, `n_encounters`, `n_port_visits`, `n_port_visits_ru` (pavilionul portului `RUS`), `share_port_visits_ru`, `n_identities`, `n_flags`, `n_names` (până la data limită), `ais_days`.
- 🧮 Modelul primește rate la 30 de zile de AIS (`gaps_per30` etc.), plus `max_gap_hours`, `share_port_visits_ru` și numerele de identități (lista `MODEL_FEATURES`). Explicația folosește valorile brute. `ais_days` nu intră în model; este baza și normalizatorul.
- 🧮 Trăsăturile radar (`ais_no_radar_return` din `shadowaudit/xref.py`) nu sunt incluse. Avem treceri Sentinel-1 procesate doar pentru 4 zile deasupra Varnei, cu AIS sintetic, deci nu există nimic real de atașat. Ieșirea are `radar_passes = 0` ca loc pregătit.

### Modelul

- 🧮 Referință (baseline): ordonare numai după golurile AIS la 30 de zile (`gaps_per30`).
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
- 🧮 `python -m shadowaudit.risk.dataset --allowed-types <tipuri>`: descarcă setul în `data/gfw/dataset/` (în `.gitignore`), cu buget `--max-requests 20000` (limita GFW este 50.000 pe zi).
- 🧮 `python -m shadowaudit.risk.train` și `python -m shadowaudit.risk.score --imo <IMO>`. Fără set pe disc, `train` spune ce lipsește și iese cu codul 2.
- ⚠️ `probe.py` și `dataset.py` sunt testate numai cu un client GFW fals, nu cu API-ul real. Descoperirea comparațiilor are nevoie de două metode care nu există încă în `gfw.py`: căutarea evenimentelor într-o zonă (`POST /v3/events` cu `geometry`) și identitățile după id-ul GFW al navei.

### Limite

- ✅ Golurile AIS „probabil intenționate” din GFW cer cel puțin 12 ore și un început la cel puțin 50 de mile marine de țărm ([data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats)). Lângă Varna ele nu pot apărea.
- ❓ Presupunem că `n_gaps_intentional` va fi rar nenul în Marea Neagră (mare închisă, puține puncte la peste 50 de mile marine de țărm). Nemăsurat; de verificat cu `probe.py`.
- ⚠️ Tipul de întâlnire tanker-tanker nu este documentat de GFW, deci transferurile ship-to-ship între petroliere probabil lipsesc din `n_encounters` (vezi secțiunea despre clientul GFW).
- 🧮 Trăsăturile radar nu sunt incluse (motivul este mai sus).
- ⚠️ Problema pozitiv-neetichetat: precizia este o limită de jos.
- ❓ Lista UE poate veni după listările SUA/UK; nu am verificat.
- ⚠️ Datele GFW sunt CC BY-NC 4.0, doar uz necomercial; rapoartele poartă „Powered by Global Fishing Watch”.

### Rezultate

- ❓ Nu există încă rezultate: nu avem token GFW, deci nu există date reale. Testele rulează numai pe nave sintetice (`SYNTH`, IMO care nu trece cifra de control) și numerele lor nu spun nimic despre nave reale.

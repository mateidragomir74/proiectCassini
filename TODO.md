# ShadowAudit: TODO

Ce avem și ce mai e de făcut. Bifează `[x]` când termini și scrie cine se ocupă (`@nume`) lângă task.
Ultima actualizare: 2026-11-28.

Legendă: ✅ gata · 🟡 făcut, dar doar pe `hackathon-build` (nu e în `main`) · ⬜ de făcut ·
💬 idee nediscutată: **nu se implementează până nu decide echipa**

---

## Gata

- ✅ Căutare scene Sentinel-1 GRD pe Planetary Computer (`shadowaudit/s1/catalog.py`)
- ✅ Citire VV doar pe zona de interes, warp pe grilă UTM 20 m (`shadowaudit/s1/grd.py`)
- ✅ Zonă de interes Varna (`shadowaudit/aoi.py`)
- ✅ Mască de uscat din coastline OSM + distanța până la mal (`shadowaudit/coast.py`)
- ✅ Detector de nave CFAR (`shadowaudit/ships.py`) + teste
- ✅ CLI `detect_pass` → `targets.geojson`, `overview.png`, `chips.png`
- ✅ Server web (deploy automat din `main`) + baza de date PocketBase, documentate în `AGENTS.md`

## Făcut pe `hackathon-build`, de adus în `main`

- 🟡 Recorder AIS live de la aisstream.io + stocare CSV zilnică (`shadowaudit/ais/`)
- 🟡 Generator de trafic AIS sintetic (`SYNTH ...`, MMSI 900…, IMO invalid)
- 🟡 Cross-reference AIS–radar (`xref.py`, `match_pass.py`): potrivite, ținte întunecate, AIS oprit, nave mari fără ecou radar
- 🟡 Detectorul măsoară mărimea navei pe nucleul luminos
- [ ] **Merge `hackathon-build` → `main`** (rulează mai întâi `pytest` local; `main` = producție)

## De făcut

### Date și pipeline
- [ ] Înregistrăm AIS real peste Varna în timpul hackathonului (cât mai multe ore, să prindem trecerile S1)
- [ ] Procesăm mai multe treceri Sentinel-1 peste Varna (istoric pe 30–90 de zile)
- [ ] Zonă de interes Constanța (radar real + AIS simulat, etichetat clar)
- [ ] Filtru pentru structuri fixe (platforme, geamanduri) care apar ca ținte false
- [ ] Măști de ancoraje (să nu raportăm cozile din rada portului ca ship-to-ship)
- [ ] Hotărâm distanța de coastă: README zice 250 m, codul folosește 400 m

### Detecții forensice
- [ ] Reguli AIS: goluri > 30 min, salturi imposibile, staționare suspectă
- [ ] Ship-to-ship: două ținte la < 400 m în larg, cel puțin una fără AIS, în afara ancorajelor
- [ ] Zone de bruiaj GNSS: multe nave cu anomalii în aceeași zonă în același timp
- [ ] Infrastructură critică: coridoare de cabluri, conducte și platforme (EMODnet / TeleGeography / OSM) + alertă la staționare

### Scor, istoric, dosar
- [ ] Bază de istoric indexată pe IMO și pe celulă de hartă (colecții PocketBase, schema în `schema/*.json`)
- [ ] Regula „fără date din viitor”: evenimentele intră la momentul procesării scenei
- [ ] Motor de scor 0–100. Ponderile din README rămân doar ca variantă de rezervă (fără sursă); ținta e scorul învățat de mai jos
- [ ] Hartă de hotspot-uri + prognoză de risc pe zone
- [ ] Export dosar PDF/JSON (imagini radar, ID-uri de scenă, timestamp UTC, disclaimer)
- [ ] Regula `ais_position_contradicted` (poziție AIS contrazisă de radar, 29 nov): `site.py` încă exportă ținta revendicată ca „dark”; la următoarea reconstruire a demo-ului trebuie clasa „spoofed” în `layers.json` (acum o face doar `app.js`, pentru cazurile din PocketBase). Pragurile (20 km, 40 m / 25%, +30) sunt de calibrat pe date reale

### AI: scor învățat din lista de sancțiuni UE (ales pe 2026-11-28)

Înlocuiește ponderile inventate ale scorului cu un model antrenat pe navele pe care UE le-a sancționat deja.
Testul principal: **ar fi marcat ShadowAudit navele sancționate înainte de sancțiune, și cu câte săptămâni?**
De ce, riscuri și surse: [research/09-idei-din-todo.md](research/09-idei-din-todo.md#ai-scor-învățat-din-lista-de-sancțiuni-ue).

- [ ] **Discuție cu mentorul** (data science / AI): model, metrică, scurgeri de date din viitor (lista de întrebări e în research/09)
- [x] **Sursa de AIS istoric**: găsită, API-ul Global Fishing Watch v3 (evenimente istorice, gratuit). **Doar uz necomercial**, detalii în research/09
- [ ] Cont GFW + token (în `.env.local`, niciodată în cod sau în browser) și atribuirea „Powered by Global Fishing Watch”
- [ ] Testăm: căutare navă după IMO → ID GFW → golurile ei; verificăm de la ce an există istoric
- [ ] Decizie: îi scriem lui GFW despre uz comercial sau rămâne prototip de cercetare în pitch?
- [ ] Lista navelor sancționate de UE cu **data listării** fiecăreia (din anexele regulamentelor / comunicatele Consiliului), în format tabel: IMO, nume, pachet, dată
- [ ] Caracteristici pe navă, calculate **doar din datele de dinainte de data-limită**: goluri AIS, `ais_no_radar_return`, ținte întunecate din apropiere, întâlniri în larg, salturi de poziție
- [ ] Grup de comparație: nave care nu sunt pe listă (atenție, nu sunt neapărat „curate”)
- [ ] Antrenare cu separare în timp: învățăm pe navele sancționate până la o dată, testăm pe cele sancționate după
- [ ] Cifra pentru pitch: câte dintre navele sancționate ulterior erau în topul scorurilor și cu câte săptămâni înainte
- [ ] Explicația scorului pe navă (ce caracteristici l-au urcat), pentru dosar și pentru bănci
- [ ] Afișăm și incertitudinea: pe câte treceri radar și câte zile de AIS se bazează scorul

### Galileo
- [ ] Hotărâm ce arătăm concret la demo (README: `[TBA]`)
- [ ] Verificator de loguri OSNMA pe date de test reale + credit de până la −20 puncte

### API și web
- [ ] API FastAPI: `/api/v1/vessel/{imo}/audit`, `/hotspots`, `/dossier/{imo}.pdf`, `/osnma-verify`
- [ ] `deploy/start.sh` + `fastapi`/`uvicorn` în `requirements.txt` (să nu mai apară pagina goală pe site)
- [ ] Dashboard: căutare IMO, listă de pre-sosire, timeline radar, hartă cu hotspot-uri și infrastructură
- [ ] Hotărâm stack-ul de frontend
- [ ] Badge vizibil pe date: `REAL DATA` / `SIMULATED AIS` / `INJECTED`
- [ ] Scenariu demo pentru IMO 9412830 (simulat, etichetat ca atare)

### AI: scor învățat din lista de sancțiuni UE
Modul experimental `shadowaudit/risk/`, explicat în [research/10-scor-ai.md](research/10-scor-ai.md). Nu înlocuiește ponderile din `events.py`. Notă: secțiunea poate trebui unită cu versiunea unui coleg (același titlu, nepublicată).

- [x] Lista UE din Jurnalul Oficial (`risk/sanctions.py`, `data/sanctions/eu_vessels.csv`)
- [x] Client GFW cu cache (`risk/gfw.py`)
- [x] Grup de comparație (`risk/dataset.py`)
- [x] Caracteristici fără date din viitor, cu test (`risk/features.py`)
- [x] Model + referință (`risk/model.py`)
- [x] Evaluare de avertisment timpuriu (`risk/evaluate.py`)
- [x] Explicație și „date insuficiente” (`model.explain`, `score.py`)
- [x] CLI `train` și `score` (`risk/train.py`, `risk/score.py`)
- [x] `research/10-scor-ai.md`
- [ ] Discuția cu mentorul despre parametrii provizorii (tabelul din secțiunea 11 a `10-scor-ai.md`)
- [ ] Caracteristici radar, când există treceri procesate cu AIS real (acum `radar_passes = 0`)
- [ ] Integrarea în site/raport: nefăcută, nehotărâtă
- [ ] Grup de comparație mai mare (și alte regiuni)

### 💬 IDEE NOUĂ: de discutat în echipă ÎNAINTE de implementare (doar dacă mai avem timp)

Propusă de Matei pe 2026-11-28. **Nu se implementează nimic până nu decide echipa.** Ce o susține și ce
riscuri are: [research/09-idei-din-todo.md](research/09-idei-din-todo.md#idee-nouă-nave-recomandate-și-motor-de-căutare).

- [ ] 💬 **Secțiunea „nave recomandate”:** lista navelor fără indicatori de risc în perioada auditată, ordonate după nivelul de siguranță
- [ ] 💬 **Motor de căutare pentru companii:** firma caută o navă potrivită, nu doar verifică una pe care o are deja
- [ ] 💬 **Potrivire cu tipul de marfă:** vrachier / tanc / container / general cargo, după ce are firma de transportat
- [ ] 💬 **Model de plată:** plată per navă verificată SAU abonament care dă acces la navele recomandate (de ales unul sau ambele)
- [ ] 💬 Decizie: intră în pitch ca roadmap sau rămâne doar notată?

### Pitch și predare
- [ ] Lămurim proveniența: README spune că refolosim `EyeintheSky`, `AGENTS.md` spune „cod scris în timpul evenimentului”
- [ ] Unificăm README-ul din repo cu `ShadowAudit_README.md` (și corectăm numele de module: `s1/` vs `sar/`, `xref.py` vs `xref/match.py`)
- [ ] Rezultate de validare (treceri procesate, detecții, rată de potrivire AIS–radar, precizie/recall pe scenarii)
- [ ] Echipă și roluri, licență
- [ ] Prețuri (min. 5 interviuri / scrisori de intenție), costuri cloud și AIS
- [ ] Screenshot-uri, video demo de 3 min, pitch deck, link demo live

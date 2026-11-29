# 10: Scor de risc învățat din lista de sancțiuni UE (`shadowaudit/risk/`)

Cod: `shadowaudit/risk/` (`sanctions.py`, `gfw.py`, `dataset.py`, `features.py`, `model.py`, `evaluate.py`, `train.py`, `score.py`, `probe.py`). Teste: `tests/test_sanctions.py`, `test_gfw.py`, `test_risk_features.py`, `test_risk_model.py`, `test_risk_dataset.py`, `test_risk_train.py`, `test_risk_eval_honesty.py`, `test_risk_synth.py` (date sintetice, fără rețea).

Starea: lista UE la **2026-07-24** (verificată 2026-11-28). Toate măsurătorile de mai jos sunt din rularea reală din **2026-11-28**, dacă nu scrie altă dată. Sursa lor este raportul de antrenare, copiat în git ca [`data/10-raport-antrenare.md`](data/10-raport-antrenare.md) (și [`.json`](data/10-raport-antrenare.json)); originalul `runs/risk/report.md` nu este în git. Raportul are doar cifre agregate: nici un IMO, nume sau scor per navă (rândurile per navă stau în `runs/risk/report_vessels.json`, local). Mărcile ✅ 🧮 ⚠️ ❓ sunt cele din `AGENTS.md` §4.

## 1. Pe scurt

- 🧮 Este un model experimental (regresie logistică) care dă fiecărei nave un scor 0–100 din comportamentul ei în Global Fishing Watch (GFW), numai dinainte de data listării. Etichetele vin din lista UE de nave sancționate (Anexa XLII la Regulamentul 833/2014).
- 🧮 Antrenare pe pachetele 14–19 și cel nenumerotat din decembrie 2025 (200 de nave listate, 960 de comparație). Test pe pachetele 20 și 21 (2026): 25 de nave listate, 119 de comparație (n = 144), 2026-11-28.
- 🧮 La pragul 90, în ziua limită, 8 din cele 25 de nave listate sunt peste prag, iar 8 din cele 119 de comparație tot (n = 144). Deci 8 din 16 alerte au fost nave listate; ponderea navelor listate în setul de test este 25 din 144.
- 🧮 PR-AUC pe test: 0,346 (IÎ 95 % 0,202–0,558), față de 0,174 la ordonare întâmplătoare. Test de permutare: p = 0,0149 (200 de permutări).
- ⚠️ Semnalul vine în mare parte din schimbări de identitate (pavilioane, nume) și din ponderea vizitelor în porturi rusești. Modelul cu doar cele 3 trăsături de identitate are PR-AUC 0,298 (n = 144).
- ⚠️ Limite: set de test mic, intervale largi, doar 25 din 85 de nave listate în 2026 au activitate în Marea Neagră în GFW, comparațiile sunt alese de noi, iar „nesancționat” nu înseamnă „curat”. Este un rezultat de prototip.
- ⚠️ Nu înlocuiește ponderile scrise de mână din `shadowaudit/events.py`; este un modul separat, experimental. Semnalele radar nu sunt în el.
- 🧮 Tipul navei nu explică rezultatul: cu ambele clase restrânse la tipul GFW `OTHER_NON_FISHING`, PR-AUC pe test este 0,747 (IÎ 95 % 0,557–0,891) față de o pondere de 0,339 (n = 56, 19 pozitive), p = 0,0050 (secțiunea 7, rulare de sensibilitate, nu modelul salvat).
- ⚠️ Datele GFW sunt CC BY-NC 4.0, doar uz necomercial. ⚠️ Termenii API GFW interzic „derivative products from the API”; nu știm dacă un model antrenat intră aici (secțiunea 3, întrebarea 36).

## 2. Date: lista de sancțiuni UE (`risk/sanctions.py`, `data/sanctions/eu_vessels.csv`)

Situația la **24.7.2026**: ultima versiune consolidată a Regulamentului 833/2014, verificată pe 28.11.2026.

### Unde e lista

- ✅ Lista este **Anexa XLII** a Regulamentului (UE) nr. 833/2014 al Consiliului, cu titlul „List of vessels referred to in Article 3s” ([text consolidat 24.7.2026](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02014R0833-20260724)).
- ✅ Articolul 3s și Anexa XLII au fost introduse de pachetul 14, [Regulamentul (UE) 2024/1745](https://eur-lex.europa.eu/eli/reg/2024/1745/oj) („The following Annex is added…”).
- ✅ Fiecare rând din anexă are cinci coloane: număr, numele navei, numărul IMO, motivul includerii („Article 3s(2), point (b): …”) și „Date of application” (sursa: aceleași acte).
- ✅ Navele șterse din listă apar doar în text, de exemplu „entries 175, 176 and 177 are deleted” ([2025/1494, Anexa IX](https://eur-lex.europa.eu/eli/reg/2025/1494/oj)).

### Cum luăm datele și de ce nu direct din EUR-Lex

- ⚠️ Paginile EUR-Lex răspund scripturilor cu HTTP 202 și o provocare anti-bot (AWS WAF). Asta a observat un coleg pe 28.11.2026, nu o pagină oficială. Nici noi n-am putut citi nota legală EUR-Lex prin fetch automat.
- 🧮 Folosim depozitul CELLAR al Oficiului pentru Publicații, care servește aceleași documente: `GET http://publications.europa.eu/resource/celex/<CELEX>` cu `Accept: application/xhtml+xml`, `Accept-Language: eng`. Am verificat noi: răspunsul e HTTP 200, cu XHTML-ul actului (aceleași tabele ca în EUR-Lex).
- 🧮 Versiunile consolidate și actele care modifică 833/2014 le-am listat prin [endpoint-ul SPARQL](https://publications.europa.eu/webapi/rdf/sparql) (`--discover`). Pe 28.11.2026, cea mai nouă versiune consolidată era `02014R0833-20260724`.
- ✅ Ultimul act care modifică 833/2014 este [2026/2632](https://eur-lex.europa.eu/eli/reg/2026/2632/oj) (adoptat 25.11.2026, publicat în JO 26.11.2026 după antetul actului). Atinge Anexa IV, nu Anexa XLII. Codul verifică și 2024/2465, 2024/2761, 2026/124 și 2026/1805: niciunul nu atinge Anexa XLII.
- 🧮 Documentele stau în `cache/eurlex/` (în afara git-ului). Pentru construcția din 28.11.2026 au fost 4 interogări SPARQL, 8 versiuni consolidate și actul 2024/2761 descărcate, la cel puțin 1 s una de alta. Restul documentelor erau deja descărcate.

### Actele și numărătorile (🧮, ieșirea scriptului)

`python -m shadowaudit.risk.sanctions` parcurge actele în ordine și reface anexa după fiecare. „Intrări” înseamnă rânduri numerotate. Un IMO poate apărea în două intrări.

| Pachet | Act | Publicat în JO | Se aplică de la | Tip | Intrări adăugate | Înlocuite | Șterse | IMO noi | IMO scoase | Intrări în vigoare | IMO în vigoare |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 | [2024/1745](https://eur-lex.europa.eu/eli/reg/2024/1745/oj) | 24.6.2024 | 25.6.2024 | anexă nouă | 27 | 0 | 0 | 27 | 0 | 27 | 27 |
| 15 | [2024/3192](https://eur-lex.europa.eu/eli/reg/2024/3192/oj) | 16.12.2024 | 17.12.2024 | anexă înlocuită | 52 | 0 | 0 | 52 | 0 | 79 | 79 |
| 16 | [2025/395](https://eur-lex.europa.eu/eli/reg/2025/395/oj) | 24.2.2025 | 25.2.2025 | anexă înlocuită | 74 | 0 | 0 | 74 | 0 | 153 | 153 |
| 17 | [2025/932](https://eur-lex.europa.eu/eli/reg/2025/932/oj) | 20.5.2025 | 21.5.2025 | anexă înlocuită | 189 | 0 | 0 | 189 | 0 | 342 | 342 |
| 18 | [2025/1494](https://eur-lex.europa.eu/eli/reg/2025/1494/oj) | 19.7.2025 | 20.7.2025 | modificare | 105 | 7 | 3 | 106 | 4 | 444 | 444 |
| 19 | [2025/2033](https://eur-lex.europa.eu/eli/reg/2025/2033/oj) | 23.10.2025 | 24.10.2025 | modificare | 117 | 0 | 4 | 116 | 4 | 557 | 556 |
| fără număr | [2025/2618](https://eur-lex.europa.eu/eli/reg/2025/2618/oj) | 18.12.2025 | 19.12.2025 | modificare | 41 | 0 | 0 | 41 | 0 | 598 | 597 |
| 20 | [2026/506](https://eur-lex.europa.eu/eli/reg/2026/506/oj) | 23.4.2026 | 24.4.2026 | modificare | 46 | 0 | 11 | 45 | 10 | 633 | 632 |
| 21 | [2026/1848](https://eur-lex.europa.eu/eli/reg/2026/1848/oj) | 23.7.2026 | 24.7.2026 | modificare | 41 | 1 | 0 | 40 | 0 | 674 | 672 |

- ✅ Data publicării vine din antetul fiecărui act (`oj-hd-date`). La 2025/1494 antetul spune 19.7.2025. Interogarea SPARQL dă 18.7.2025, care e data adoptării, nu a publicării.
- 🧮 Calcul de control: 27 + 52 + 74 + 189 + 105 + 117 + 41 + 46 + 41 = 692 intrări adăugate. Scădem 3 + 4 + 11 = 18 intrări șterse și rămân 674 intrări. Exact atâtea are textul consolidat din 24.7.2026.
- 🧮 Anexa refăcută după fiecare act e **identică** (număr de intrare, IMO, dată) cu versiunea consolidată corespunzătoare: 25.6.2024, 17.12.2024, 25.2.2025, 21.5.2025, 20.7.2025, 24.10.2025, 19.12.2025, 24.4.2026 și 24.7.2026.
- 🧮 Pe date de aplicare, textul consolidat din 24.7.2026 are 25, 50, 74, 183, 103, 111, 41, 46 și 41 de intrări. Sunt mai puține decât cele adăugate la pachetele 14, 15, 17, 18 și 19, pentru că o parte din intrări au fost șterse între timp.
- 🧮 **Total: 690 de IMO listate vreodată, 672 listate acum, 18 scoase. Toate cele 690 de numere IMO au cifra de control corectă** (`imo.is_valid`). Un IMO greșit ar fi rămas în fișier cu `imo_valid=0`, dar nu există niciunul.
- 🧮 Pachetele de test (20 și 21) au 45 + 40 = 85 de IMO noi; 85 este și numărul de nave „listate” din raportul de antrenare.

### Ștergeri (delistings) și cazuri speciale

- ✅ Ștergeri: 2025/1494 șterge intrările 175, 176 și 177. 2025/2033 șterge intrările 14, 15, 260 și 329. 2026/506 șterge intrările 51, 72, 315, 437, 445, 448, 449, 504, 516, 532 și 553 (textele actelor de mai sus).
- 🧮 Cele 18 ștergeri de intrări înseamnă 17 nave scoase de tot. Intrarea 553 (AURA 1, IMO 9472634) era a doua intrare a aceleiași nave, care rămâne listată prin cealaltă intrare. Al 18-lea IMO scos este 7381556 (Ocean Jupiter, mai jos).
- 🧮 În `eu_vessels.csv` sunt 690 de rânduri, din care 18 au `delisted_on` completat.
- ⚠️ **Ocean Jupiter.** 2025/1494 înlocuiește intrarea 304 cu același nume și aceeași dată de aplicare (21.5.2025), dar cu alt IMO: 7381556 devine 9308170. Actul nu explică de ce. Noi tratăm schimbarea ca o corectură. 9308170 primește listarea inițială (2025/932, 21.5.2025). 7381556 rămâne în fișier, marcat scos din listă de 2025/1494 la 20.7.2025. Atenție: numărul 9308170 a apărut public abia pe 19.7.2025. De aici vine diferența dintre „IMO noi” (106) și intrările adăugate (105) la pachetul 18. ❓ Nu am verificat cărei nave i-a aparținut 7381556 (întrebare pentru mentor, vezi `intrebari-deschise.md`).
- 🧮 Celelalte înlocuiri (intrările 66, 111, 112, 141, 283 și 284 în 2025/1494, intrarea 629 în 2026/1848) păstrează IMO-ul și data. Se schimbă numele (de exemplu „KRITI VIGOR” devine „STORMBRINGER (ex KRITI VIGOR)”) sau motivul.
- ✅ **Dubluri în textul oficial**: IMO 9333670 (MIKHAIL ULYANOV) apare la intrările 586 și 616. IMO 8862935 apare la intrările 633 și 686 ([text consolidat](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02014R0833-20260724)). În CSV fiecare IMO apare o singură dată, cu data primei intrări.
- ⚠️ Intrarea 217 (Hatti, 9247883) e scrisă în [2025/932](https://eur-lex.europa.eu/eli/reg/2025/932/oj) „Article 3s, paragraph 2(2), point (b)”, o formulare neobișnuită. Noi o citim ca punctul (b); e interpretarea noastră.
- 🧮 Scriptul nu a găsit nicio navă reintrodusă după ce fusese scoasă.
- 🧮 Numerele intrărilor sunt continue în fiecare act (de exemplu 343–447 în pachetul 18, 448–564 în 19, 565–605 în actul din decembrie 2025, 606–651 în 20, 652–692 în 21). Deci niciun rând nu a fost sărit la citire, nici cel cu un IMO scris greșit.

### Motivele includerii (🧮, pe cele 690 de IMO, după cel mai nou text în care apare nava)

Formulările sunt cele din anexă (Articolul 3s alineatul (2)).

| Punct | Ce spune anexa (prescurtat) | Listate vreodată | Listate acum |
|---|---|---|---|
| (b) | transportă țiței sau produse petroliere (Anexa XXV) din Rusia și practică transport neregulamentar și cu risc ridicat (rezoluția OMI A.1192(33)) | 572 | 559 |
| (b)+(c) | ambele puncte | 31 | 31 |
| (b)+(f) | ambele puncte | 1 | 1 |
| (c) | contribuie la exploatarea sau extinderea sectorului energetic rusesc | 32 | 27 |
| (g) | deținute, navlosite sau operate de persoane din Anexa I la Regulamentul 269/2014 | 26 | 26 |
| (d) | subminează securitatea alimentară a Ucrainei (de exemplu grâne ucrainene furate) sau patrimoniul ei cultural | 15 | 15 |
| (a) | transportă bunuri pentru sectorul de apărare și securitate, din sau spre Rusia | 5 | 5 |
| (a)+(g) | ambele puncte | 1 | 1 |
| (h) | prestează servicii (buncheraj, remorcaj) navelor listate la punctele (a)–(g) | 5 | 5 |
| (f) | facilitează încălcarea sau eludarea regulamentelor de sancțiuni | 2 | 2 |

- 🧮 Petrolul domină: 572 + 31 + 1 = **604 din 690** de IMO citează punctul (b), adică 87,5%.
- ⚠️ Motivul poate fi schimbat între acte. Pentru IMO 9610808, 9322956 și 9309576, punctul s-a schimbat din (g) în (b). Coloana `grounds_point` păstrează cel mai nou text, nu motivul de la listare.

### Ce dată folosim ca dată a listării și ca dată limită (cutoff)

- 🧮 Alegerea noastră: `listed_on` este coloana „Date of application” din anexă, la prima intrare a navei.
- ✅ Actele verificate (2024/1745, 2025/1494, 2026/1848) intră în vigoare „on the day following that of its publication in the Official Journal”.
- 🧮 La toate intrările noi din toate cele nouă acte, data de aplicare este exact ziua de după publicare. Scriptul ar fi semnalat orice abatere și nu a semnalat niciuna. Singura excepție e IMO-ul corectat de la Ocean Jupiter (vezi mai sus).
- 🧮 **Data limită a modelului este `oj_date`**, data publicării în Jurnalul Oficial (cu o zi înaintea lui `listed_on`), la ora 00:00 UTC (`features.as_instant`). Modelul folosește doar comportamentul de dinaintea ei, pentru că din acea zi lista e publică. Nimic din ziua publicării nu intră. Pentru o navă în mai multe pachete se ia cea mai mică `oj_date` (`dataset.listings`).
- 🧮 Datele limită pe pachete (raport, 2026-11-28): 14: 2024-06-24, 15: 2024-12-16, 16: 2025-02-24, 17: 2025-05-20, 18: 2025-07-19, 19: 2025-10-23, nenumerat (dec. 2025): 2025-12-18, 20: 2026-04-23, 21: 2026-07-23.
- ❓ Alegerea orei 00:00 UTC și a datei publicării ca limită este provizorie, de discutat cu mentorul.
- ❓ Data publicării nu e neapărat prima zi în care lumea a aflat. Pachetele sunt anunțate politic înainte de publicare și unele nave pot fi ținta presei sau a altor liste mai devreme. N-am măsurat acest efect.

### Limite ale listei

- ❓ **SUA (OFAC) și Marea Britanie (OFSI/FCDO)** au propriile liste de nave. Multe dintre aceste nave pot fi sancționate acolo mai devreme. Nu am verificat. Pentru model, o navă sancționată întâi de SUA poate avea comportament de „după sancțiune” înainte de data UE.
- ⚠️ `name` este numele din cel mai nou text oficial în care apare nava, iar `other_names` sunt alte forme văzute în actele anterioare. La momentul listării nava putea avea alt nume. Nu avem istoricul de nume din afara anexei.
- ⚠️ Lista e o etichetă de „sancționată de UE”, nu o dovadă de comportament ilegal la o anumită dată. Motivele (a)–(h) sunt foarte diferite. Doar punctul (b) vorbește direct de transport cu risc ridicat.
- ❓ Licența de reutilizare a textelor EUR-Lex: pagina [Commission legal notice](https://commission.europa.eu/legal-notice_en) spune că politica de reutilizare a Comisiei e pusă în aplicare prin Decizia din 12 decembrie 2011 (2011/833/UE). N-am putut citi nota legală EUR-Lex (blocată pentru scripturi), deci nu am confirmat că decizia acoperă textele publicate în Jurnalul Oficial.
- 🧮 Lista e valabilă la 24.7.2026. Un pachet nou adaugă nave noi. Pentru actualizare: `python -m shadowaudit.risk.sanctions --discover`, apoi actul nou se adaugă în `ACTS` și se rulează din nou scriptul.

## 3. Date: Global Fishing Watch (`shadowaudit/risk/gfw.py`)

Cod: `shadowaudit/risk/gfw.py`, teste: `tests/test_gfw.py` (fără rețea). Cheia (token) se citește din `GFW_API_TOKEN` sau din `.env.local` și nu se scrie nicăieri (nici în cache, nici în erori). Răspunsurile se salvează în `data/gfw/` (în `.gitignore`), un fișier per cerere.

### Licență și limite

- ✅ Datele sunt **CC BY-NC 4.0, doar uz necomercial**, cu mențiunea „Powered by Global Fishing Watch” ([licență și limite](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits)). Constanta `ATTRIBUTION` din cod; fiecare raport și fiecare ieșire a `score` o poartă.
- ✅ Limite: 50.000 de cereri pe zi și 1.500.000 pe lună; peste limită răspunsul este HTTP 429 (aceeași pagină). Clientul reîncearcă la 429 și 5xx, maximum 5 încercări (`MAX_TRIES`), și numără cererile (`requests_made`). Acceptă 200 și 201.
- ⚠️ Un produs comercial nu poate folosi aceste date; ar avea nevoie de altă sursă de istoric AIS (întrebare pentru mentor).

### Termenii de utilizare ai API-ului (citiți pe 2026-11-28)

Termenii API stau pe aceeași pagină [License & rate limits](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits), secțiunile 1–8 („Terms of Use”), fără dată de actualizare (secțiunea 8.A: modificările se aplică de la publicare). Pagina [Our APIs](https://globalfishingwatch.org/our-apis/) trimite la ei („terms of use and attribute”). Site-ul are și [Terms of Use](https://globalfishingwatch.org/terms-of-use/) generali („Last Modified: May 21, 2021”). Textul de mai jos e verificat pe HTML-ul brut al paginilor (descărcat 2026-11-28); pagina de token-uri (cere cont) nu am citit-o. Pe ce ne privește:

- ✅ **Necomercial** (1.C): serviciile sunt doar pentru uz necomercial, după CC BY-NC 4.0; aplicația nu trebuie să fie destinată „primarily or materially” avantajului comercial sau plății.
- ⚠️ Un prototip de hackathon e necomercial, dar hackathonul CASSINI are premii și ideea e prezentată ca afacere. Nu am decis noi dacă asta e „directed towards commercial advantage”. Întrebarea 36.
- ✅ **Atribuire** (3.A): pe un site, grafic sau vizualizare, textul „Powered by Global Fishing Watch.” cu link, sau o mențiune lungă (an, set de date, versiune, interval, data accesului); 3.B cere ca partenerii și utilizatorii din aval să o păstreze. Avem `ATTRIBUTION` pe fiecare raport și ieșire.
- ⚠️ **Redistribuire**: termenii API nu au o regulă generală (căutare în text: nici „redistribute”, nici „resell”); 4.B–4.C spun că fiecare set de date are propria licență, care trebuie respectată (aici CC BY-NC 4.0). Token-ul nu se dă altora și nu se pune într-o interfață publică (2.G).
- ⚠️ **Produse derivate** (2.E): aceeași propoziție interzice reverse-engineering-ul, încercarea de a afla sau modifica codul sursă al API-ului „or create any derivative products from the API”. Contextul e codul API-ului, dar textul nu spune clar că e doar atât. **Un model antrenat pe răspunsuri API, cu coeficienții salvați, poate fi citit ca „produs derivat”. Nu am interpretat noi clauza; este un posibil blocaj.** Întrebarea 36.
- ❓ **Antrenarea modelelor / învățare automată**: nici termenii API, nici cei ai site-ului nu le pomenesc (căutare în textul termenilor API: 0 apariții pentru „machine”, „model”, „train”).
- ✅ **Cache**: pagina recomandă la limite „Store frequently accessed data locally” (secțiunea despre limite). ⚠️ Nu am găsit altă regulă despre stocare (0 apariții pentru „cache”). Noi păstrăm răspunsurile în `data/gfw/` (gitignored, nepublicate).
- ✅ Termenii site-ului permit, pentru materialele CC BY-NC, să fie modificate și refolosite („remix, tweak, and build upon”) necomercial, cu atribuire, și interzic extragerea prin scraping de pe site (noi folosim API-ul, nu site-ul).

### Ce apelează clientul

- 🧮 `GET /v3/vessels/search` (dataset `public-global-vessel-identity:latest`, `where=imo="..."`): toate identitățile raportate de navă. Forma `where` funcționează: GFW o traduce în `selfReportedInfo.imo='…' OR registryInfo.imo='…'` (răspuns real, 2026-11-28). O identitate fără IMO raportat prin AIS primește IMO-ul din registru, dacă registrul are unul singur (`parse_identities`).
- 🧮 `GET /v3/vessels?ids[0..]` (`identities_by_vessel_id`): identitățile după id-ul GFW, câte 50 de id-uri pe cerere (`IDS_PER_IDENTITY_CALL`). Răspunsul are aceeași formă ca la căutare (verificat pe 2026-11-28 cu un singur id; o cerere cu 50 de id-uri nu a fost încercată). ⚠️ `dataset.build` nu folosește această metodă: rândurile 4Wings au deja IMO și tip.
- 🧮 `GET /v3/events` (seturile `gaps`, `loitering`, `port-visits`; `encounters` doar la cerere), paginat cu `limit`/`offset`/`nextOffset`, maximum 20 de id-uri per cerere (`VESSELS_PER_CALL`). `PAGE_LIMIT = 1000`. 🧮 Pe 2026-11-28, 7 din 138 de răspunsuri salvate au peste 100 de evenimente și niciunul nu este trunchiat (`nextOffset` se urmează oricum). ✅ [Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events)
- 🧮 `POST /v3/4wings/report` (`presence_report`): navele prezente într-un poligon într-o perioadă. Parametri: `datasets[0]=public-global-presence:latest`, `group-by=VESSEL_ID`, `date-range=a,b`, `temporal-resolution=ENTIRE`, `spatial-resolution=LOW`, `spatial-aggregation=true`, `format=JSON`, corp `{"geojson": <poligon>}`. ✅ [4Wings report](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings/report) (un singur raport pe utilizator odată, timeout la 100 s).
- ⚠️ Forma reală a răspunsului 4Wings diferă de documentație: rândurile stau în `entries[0]["public-global-presence:v5.0"]`, cu câmpuri camelCase (`vesselId`, `vesselType`, `shipName`, `imo`, `mmsi`, `hours`, `entryTimestamp`, `exitTimestamp`). Documentația scrie `vessel_id` și `vessel_type`. Clientul le citește pe amândouă.
- 🧮 Cache-ul cheie pe metodă + parametri + corp (pentru POST). Cheile GET au rămas cele vechi, deci fișierele salvate înainte se refolosesc.

### Ce acoperă GFW

- ✅ Golurile AIS (gap), staționările (loitering) și vizitele în port sunt documentate pentru toate tipurile de nave ([Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events)).
- ✅ Definiția unui gol AIS „probabil intenționat” la GFW: cel puțin 12 ore; începe la cel puțin 50 de mile marine de țărm; în zonă recepția satelit este de peste 10 poziții pe zi; nava are cel puțin 14 poziții satelit în cele 12 ore dinaintea golului ([data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats)). Limită: golurile mai aproape de țărm sunt considerate nesigure de GFW.
- ✅ Tipurile de întâlniri documentate: fishing-carrier, fishing-support, fishing-bunker, fishing-fishing, tanker-fishing, carrier-bunker, support-bunker ([Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events); pagina scrie „support-banker”, probabil o greșeală de tipar).
- ⚠️ Tanker-tanker nu apare în listă, iar măsurătoarea de mai jos a dat 0 întâlniri pentru 29 de nave. Este un indiciu, nu o dovadă, că transferurile ship-to-ship între petroliere lipsesc din setul de întâlniri GFW.
- ✅ Tipurile de navă documentate: carrier, seismic_vessel, passenger, other, support, bunker, gear, cargo, fishing, other_non_fishing, insufficient_data. Nu există valoarea „tanker”.
- 🧮 Petrolierele listate primesc tipul `OTHER_NON_FISHING` (vezi măsurătoarea). Câmpul separat `geartype` (`geartypes` în identitate) poate fi `TANKER` (văzut pe 2026-11-28); nu îl folosim încă.
- 🧮 Documentația nu dă o dată de început pentru istoricul de evenimente; am măsurat-o noi. **Istoricul există cel puțin din ianuarie 2012** (măsurat 2026-11-28, 3 nave listate, 14 id-uri GFW, `GFW.events` de la 2012-01-01, 4 cereri). Cea mai veche vizită în port: 2012-01-05, 2012-01-06 și 2012-01-28 (70–74 de vizite pe navă în 2012–2013). Cea mai veche staționare: 2012-03-02, 2012-03-03 și 2012-05-08. Goluri AIS: 0 în 2012–2013 la toate trei; în 2014–2020, un singur gol, la o singură navă, pe 2017-12-03.
- 🧮 Nici o identitate nu începe înainte de 2012: din cele 682 de nave listate găsite și stocate, 205 au prima identitate chiar pe 2012-01-01, alte 399 tot în 2012, 9 în 2013, restul 2014–2024. ⚠️ Faptul că nimic nu începe înainte de 2012 sugerează că 2012 e începutul datelor GFW, nu al navelor; nu avem o sursă GFW care să o spună.

### Ce au arătat apelurile reale (2026-11-28)

- 🧮 Tipul GFW al celor 687 de nave listate găsite (din 690 de IMO-uri listate, toate valide), luat pentru anul datei limită: `OTHER_NON_FISHING` 620, `CARGO` 62, `BUNKER` 5. `OTHER_NON_FISHING` singur acoperă 620/687 = 90,2 %, deci peste pragul de 90 % la limită. ⚠️ Dacă votează toate identitățile navei (nu doar cele active în acel an), ies 647, 35 și 5; am ales regula „doar identitățile al căror interval conține anul”. Calculul este în `dataset.measure_types`; numerele sunt în `data/gfw/dataset/manifest.json` (`type_counts_listed`).
- 🧮 Tipul vine din `combinedSourcesInfo.shiptypes` ca intervale de ani (`yearFrom`/`yearTo`), nesortate. În răspunsurile salvate pentru cele 20 de nave din sondaj, 4 identități au mai multe intervale; toate 4 au `INACTIVE` pentru un singur an (2 între intervale `CARGO`, 2 între intervale `OTHER_NON_FISHING`). De aceea clientul păstrează toate intervalele (`Identity.shiptypes`) și alege tipul anului datei limită (`Identity.shiptype_at`, `gfw.vessel_type`): votează doar identitățile cu un interval care conține anul (toate, dacă niciuna); un interval care conține anul câștigă; `INACTIVE` și `INSUFFICIENT_DATA` pierd în fața celui mai apropiat tip real; la egalitate câștigă intervalul mai vechi.
- 🧮 Golurile AIS există pentru aceste nave, dar sunt rare și departe de Marea Neagră. Pe 19 nave listate (sondajul `probe`), 2019 până la data limită a fiecăreia: 9 goluri, toate în afara dreptunghiului Mării Negre (9 cereri).
- 🧮 În pachetul 14 (19 nave listate cu tip permis, 180 de zile înainte de 2024-06-24): 3 goluri în lume, 0 în dreptunghi; 219 vizite în port și 120 de staționări în lume, din care 20 și 6 în dreptunghi.
- 🧮 Sub-obiectul real `gap` are numere ca text: `distanceKm`, `impliedSpeedKnots`, `positions12HoursBeforeSat` sunt șiruri; `durationHours`, `positionsPerDaySatReception` sunt numere. Clientul le transformă în `float` (`GAP_NUMERIC`). Evenimentele au și `boundingBox`.
- 🧮 Întâlniri (encounters): 0 evenimente pentru 100 de id-uri GFW ale celor 29 de nave listate (6 `CARGO`, 23 `OTHER_NON_FISHING`), în fereastra dinaintea datei limită a fiecăreia (11 cereri). De aceea `encounter` nu mai este descărcat implicit (`dataset.DEFAULT_KINDS`) și `encounters_per30` nu intră în model.
- 🧮 Parametrul `vesselTypes` la `/v3/events` este respins cu HTTP 422 pentru valori cu majuscule („must contain lower case characters”). Nu îl folosim.
- 🧮 `/v3/events` întoarce orice eveniment care SE SUPRAPUNE cu intervalul cerut. `POST`: pentru 1–4 martie 2024 a venit și o vizită în port din 2012 până în 2025. `GET`: în cele 138 de răspunsuri salvate (3.426 de evenimente), 22 se termină după sfârșitul intervalului și 30 încep înainte de început. De aceea `dataset.keep_window` șterge, înainte de salvare, evenimentele care se termină după data limită sau încep înainte de începutul ferestrei.
- 🧮 Găsirea navelor dintr-o zonă: am încercat două căi pe dreptunghiul Mării Negre. (a) Raportul 4Wings: o cerere, ~2 s pentru 3 sau 7 zile, 3.276 de nave (id-uri GFW) pentru 1–4 martie 2024, fiecare cu tip; 1.745 dintre ele au IMO valid. (b) `POST /v3/events` cu `geometry`: merge (HTTP 201), dar dă 8.830 de vizite în port pentru aceleași 3 zile, câte 100 pe pagină, fără IMO, deci ~89 de cereri plus căutarea identităților. Am păstrat (a).
- 🧮 Verificare a căii (a): o navă listată cu evenimente în dreptunghi pe 3–11 august 2024 apare în raportul 4Wings pentru 3–10 august 2024 (1 cerere).
- 🧮 Viteză: ~0,7 s pe cerere pentru căutări (668 de cereri în 482 s); ~1,1 s pe cerere în medie la descărcarea de probă (46 de cereri în 49 s, cu 4 rapoarte 4Wings).
- 🧮 **Construcția completă a setului, 2026-11-28: 2.278 de cereri în 2.077,2 s** (`requests_made`, `seconds` din `data/gfw/dataset/manifest.json`), sub limita `--max-requests 15000` și sub limita GFW de 50.000 pe zi.
- 🧮 Dacă o identitate nu are IMO raportat prin AIS, `parse_identities` ia IMO-ul din registru (doar dacă registrul are unul singur). Pe 2026-11-28 asta a adăugat 53 de identități la 45 dintre cele 687 de nave listate găsite. Se aplică la fel pentru comparații.

### Stare

- 🧮 Fixturile din `tests/fixtures/gfw/` pentru goluri (`events_gap.json`), identități după id (`vessels_by_id.json`) și raportul 4Wings (`presence_report.json`) au forma răspunsurilor reale din 2026-11-28, cu nume `SYNTH`, IMO care nu trec cifra de control și MMSI cu 900. Nu conțin evenimente ale navelor reale.
- ⚠️ Fixturile pentru staționări, vizite în port, întâlniri și căutare (`search_multi_identity.json`) sunt încă cele construite din documentație.

## 4. Grupul de comparație

- 🧮 Exemplele pozitive sunt navele listate de UE (secțiunea 2). Exemplele de comparație sunt nave văzute în Marea Neagră în aceeași perioadă care nu apar deloc în listă.
- 🧮 „Nelistată” înseamnă că IMO-ul nu apare deloc în CSV: niciun pachet, nici unul ulterior, nici o navă delistată (`dataset.listed_imos`). Testul `test_build_controls_never_listed_and_one_cohort`.
- 🧮 Cum le găsim (`dataset.build`): pentru fiecare cohortă (pachet), 4 perioade scurte (`DEFAULT_PERIODS = 4`, câte cel mult `DEFAULT_PERIOD_DAYS = 7` zile) împărțite egal în cele 180 de zile dinaintea datei limită (`discovery_periods`). Pentru fiecare perioadă, un raport 4Wings dă navele prezente în dreptunghi, cu IMO și tip. Păstrăm navele cu IMO valid (`imo.is_valid`), care nu apar deloc în CSV, nefolosite deja de o cohortă anterioară și cu tipul permis. Fiecare comparație este atribuită unei singure cohorte (cohortele se parcurg în ordinea datelor).
- 🧮 Câte: `controls_per_positive` comparații pentru fiecare pozitiv care are eveniment în regiune în cohorta lui, eșantionate cu `seed = 0` (`random.Random(f"{seed}:{pachet}")`). Valoarea implicită din cod este 3 (`DEFAULT_CONTROLS_PER_POSITIVE`); **rularea din 2026-11-28 a folosit 5** (`--controls-per-positive 5`), deci 225 × 5 = 1.125 de comparații.
- 🧮 Comparațiile trec prin același drum ca pozitivele: `search_imo` (toate identitățile), apoi evenimentele tuturor identităților. Altfel numărul de identități ar separa clasele artificial.
- 🧮 Tipurile permise: regula de 90 % din `measure_types` dă doar `OTHER_NON_FISHING` (secțiunea 3); rularea a folosit `--allowed-types OTHER_NON_FISHING,CARGO`, deci **CARGO este inclus** (62 de nave listate de acest tip la data limită). Același filtru se aplică pozitivelor, ca să nu poată învăța modelul tipul navei. ❓ CARGO în sau în afara setului: de discutat cu mentorul.
- ⚠️ Filtrul comun nu egalizează proporțiile. Pe rândurile notate (raport, 2026-11-28), tip GFW în anul datei limite: antrenare, pozitive 177 `OTHER_NON_FISHING` și 23 `CARGO`, comparații 275 și 685; test, pozitive 19 și 6, comparații 37 și 82. Deci 88,5 % dintre pozitivele de antrenare sunt `OTHER_NON_FISHING`, iar 71,4 % dintre comparații sunt `CARGO`. Modelul ar putea învăța în parte tipul navei. Verificarea este în secțiunea 7 (sensibilitate).
- 🧮 Rezultatul, comparații (raport, 2026-11-28): 132.690 de rânduri din rapoartele 4Wings → 32.370 cu IMO → 32.370 cu IMO valid → 30.990 niciodată listate → 28.217 nefolosite de o cohortă anterioară → 27.080 cu tip permis → 1.125 încercate și stocate → 1.079 cu eveniment în regiune.

### Problema pozitiv-neetichetat

- ⚠️ „Nesancționată” nu înseamnă „curată”. Este o problemă pozitiv-neetichetat (positive-unlabeled): printre comparații pot fi nave din flota din umbră pe care UE nu le-a listat încă. Precizia măsurată este deci o limită de jos. ⚠️ [Elkan și Noto, KDD 2008](https://doi.org/10.1145/1401890.1401920) descriu cadrul pozitiv-neetichetat; sursă neverificată de noi (nu am deschis DOI-ul).

### Părtinirea de selecție și ce am făcut

- ⚠️ Eșantionarea favorizează navele care vin des în Marea Neagră: o navă prezentă 3 zile pe an are șanse mici să cadă într-una din cele 4 perioade. Comparațiile sunt „mai locale” decât navele listate, iar pozitivele cer doar cel puțin un eveniment în regiune.
- 🧮 Efectul se vede în rândurile de antrenare (raport): mediana vizitelor în port în regiune este 7,00 la comparații (n = 960) și 4,00 la pozitive (n = 200); mediana staționărilor în lume este 1,00 la comparații și 5,50 la pozitive.
- 🧮 Ce am făcut: trăsăturile de **volum în regiune** (`loitering_per30`, `loitering_hours_per30`, `port_visits_per30`, `port_visits_ru_per30`) sunt scoase din setul implicit (`no_region_volume`). Setul `all` le păstrează și dă PR-AUC 0,435 pe test, mai mare; nu îl folosim pentru că diferența poate veni din eșantionare, nu din comportament.
- ⚠️ Corecția este parțială: ratele „în lume” conțin și evenimentele din regiune, deci distorsiunea este redusă, nu scoasă.
- ❓ Alternativă de discutat: eșantionarea comparațiilor după orele de prezență, nu după apariția într-una din 4 perioade.

## 5. Caracteristici (`shadowaudit/risk/features.py`)

Toate se calculează în fereastra dinaintea datei limită (`features.build`, `DEFAULT_WINDOW_DAYS = 180`).

- 🧮 În regiune (dreptunghiul de mai jos): `n_gaps`, `gap_hours` (suma), `n_gaps_intentional` (`Event.intentional` adevărat), `max_gap_hours`, `n_loitering`, `loitering_hours`, `n_encounters`, `n_port_visits`, `n_port_visits_ru` (pavilionul portului `RUS`), `share_port_visits_ru`.
- 🧮 În lume, aceleași nave, aceeași fereastră: `n_gaps_world`, `gap_hours_world`, `n_loitering_world`, `loitering_hours_world`, `n_port_visits_world`, `n_port_visits_ru_world` (porturi cu pavilion rusesc oriunde).
- 🧮 Identitate (până la data limită): `n_identities`, `n_flags`, `n_names`. Baze: `ais_days`, `event_days`.
- 🧮 **Cele trei numere de identitate sunt cumulate pe toată viața navei**, nu numărate în fereastra de 180 de zile: `features.build` numără toate identitățile cu `first_seen <= data de referință` (id-uri GFW distincte, pavilioane distincte, nume distincte), oricât de vechi. Deci se schimbă doar când apare o identitate nouă și nu scad niciodată. Efectul asupra avansului este în secțiunea 7.
- 🧮 Modelul primește rate la 30 de zile de AIS (`gaps_per30` etc., `RATE_DAYS = 30.0`), plus `max_gap_hours`, `share_port_visits_ru` și numerele de identități (lista `MODEL_FEATURES`, 17 nume). `ais_days` nu intră în model; este baza și normalizatorul. Explicația folosește valorile brute.
- ❓ Regiunea: `REGION_BBOX = (27.0, 40.9, 42.0, 47.4)` (lon 27,0–42,0 E, lat 40,9–47,4 N; Marea Neagră cu Marea Azov), la fel pentru pozitive și comparații (`features.in_region`). Alegere provizorie. Dreptunghiul prinde și puțin uscat și gura Bosforului.
- 🧮 O navă intră în set numai dacă are cel puțin un eveniment în regiune în fereastră (pozitive și comparații). Altfel modelul ar învăța geografia, nu comportamentul. ⚠️ Comparațiile sunt găsite prin prezența AIS în dreptunghi, nu printr-un eveniment: 1.079 din 1.125 au eveniment în regiune.
- 🧮 De ce și trăsături „în lume”: GFW marchează un gol AIS numai dacă durează cel puțin 12 ore și începe la cel puțin 50 de mile marine de țărm. În dreptunghi nu a apărut niciun gol: în rândurile de antrenare (200 de pozitive, 960 de comparații) `n_gaps` are mediana și media 0,00, iar cele patru coloane de goluri în regiune au fost scoase la potrivire (varianță zero). Mai devreme: 0 la 19 nave din sondaj și 0 la 37 de nave din pachetul 14.
- ⚠️ Intervalul de transmisie al unei identități (`transmissionDateFrom`…`To`) nu înseamnă AIS continuu. Golurile din interior nu scad `ais_days`, deci valoarea este o limită de sus (`features.ais_days`: reuniunea intervalelor identităților, intersectată cu fereastra și tăiată la data limită). Pragul de 30 de zile va respinge rar o navă; în raport, 0 din 225 de pozitive și 0 din 1.079 de comparații au fost excluse ca „date insuficiente”.
- ⚠️ **Limită: poarta „date insuficiente” nu s-a declanșat niciodată** (0 din 1.304 nave cu eveniment în regiune, 2026-11-28), pentru că `ais_days` este o limită de sus. Nu filtrează practic nimic. Nu am adăugat o poartă nouă la antrenare (ar fi schimbat modelul după ce am văzut testul). Singura poartă care chiar lucrează este „cel puțin un eveniment în Marea Neagră”.
- 🧮 A doua bază, mai cinstită: `event_days` = numărul de zile (UTC) în care începe sau se termină un eveniment folosit (`features.event_days`). Apare în explicație lângă `ais_days`. ⚠️ Subestimează: o zi pe mare fără niciun eveniment are totuși AIS.
- ⚠️ Raportul 4Wings dă ore de prezență pe navă, dar numai în dreptunghi și numai în perioadele cerute, deci nu poate înlocui `ais_days`. Ar cere un raport per navă; nu l-am făcut.
- 🧮 `encounters_per30` nu intră în model: GFW nu a dat nicio întâlnire pentru navele listate, iar setul nu mai descarcă întâlnirile (`n_encounters` are 0,00 în tabelul din raport).
- 🧮 Trăsăturile radar (`ais_no_radar_return` din `shadowaudit/xref.py`) nu sunt incluse. Avem treceri Sentinel-1 procesate doar pentru 4 zile deasupra Varnei, cu AIS sintetic, deci nu există nimic real de atașat. Ieșirea are `radar_passes = 0` ca loc pregătit.

### Seturile de trăsături (`features.FEATURE_SETS`)

| Set | Nr. | Trăsături |
|---|---|---|
| `all` | 17 (13 rămase după varianța zero) | toate din `MODEL_FEATURES` |
| `no_region_volume` (**implicit**, `DEFAULT_FEATURE_SET`) | 13 (9 rămase) | `all` fără `loitering_per30`, `loitering_hours_per30`, `port_visits_per30`, `port_visits_ru_per30` |
| `identity_only` | 3 | `n_identities`, `n_flags`, `n_names` |
| `world_only` | 5 | `gaps_world_per30`, `gap_hours_world_per30`, `loitering_world_per30`, `loitering_hours_world_per30`, `port_visits_ru_world_per30` |

- 🧮 Setul implicit este `no_region_volume` din motivul de la secțiunea 4 (părtinirea de selecție). Modelul salvat folosește 9 trăsături: `share_port_visits_ru`, `gaps_world_per30`, `gap_hours_world_per30`, `loitering_world_per30`, `loitering_hours_world_per30`, `port_visits_ru_world_per30`, `n_identities`, `n_flags`, `n_names`. Scoase pentru varianță zero pe antrenare: `gaps_per30`, `gap_hours_per30`, `gaps_intentional_per30`, `max_gap_hours` (`train.drop_constant`, listate în raport).
- 🧮 `event_ids` conține toate evenimentele folosite (în regiune și în lume); `n_events_in_region` numără doar pe cele din regiune și decide intrarea în set.

### Regula „fără viitor” și testele ei

- 🧮 Se folosesc numai evenimentele cu `end <= cutoff` și `start >= cutoff - window` (`features.window_events`). Un eveniment care traversează data limită este eliminat complet, pentru că durata lui conține viitorul. Istoricul de identitate (nume, pavilion, MMSI) numără numai înregistrările cu `first_seen <= cutoff`.
- 🧮 GFW întoarce orice eveniment care se suprapune cu intervalul cerut (secțiunea 3). Regulă fixă în `dataset.py`: cererea se termină la data limită, perioadele pentru găsirea comparațiilor se termină cu o zi înainte, iar `keep_window` șterge înainte de salvare orice eveniment care se termină după data limită sau începe înainte de începutul ferestrei. ⚠️ Regula privește fișierele setului; cache-ul brut din `data/gfw/` păstrează răspunsurile GFW așa cum au venit. ⚠️ GFW nu spune dacă ziua de sfârșit a cererii este inclusă, dar `keep_window` taie oricum la 00:00 UTC.
- 🧮 Garanție în cod: `features.build` ridică `FutureDataError` dacă primește un eveniment care se termină după data de referință, cu excepția cazului în care evenimentele au trecut prin `features.window_events` pentru aceeași dată și aceeași fereastră.
- 🧮 Teste: `test_nothing_after_the_cutoff_is_requested_or_stored` (`test_risk_dataset.py`), `test_future_event_raises_unless_prefiltered`, `test_every_used_event_is_inside_window_before_cutoff`, `test_worldwide_features_same_window_and_no_future`, `test_identity_history_only_up_to_cutoff` (`test_risk_features.py`), `test_stored_future_event_is_flagged` (`test_risk_eval_honesty.py`).
- 🧮 **Scanarea setului real stocat (raport, 2026-11-28): 101.731 de evenimente ale 1.810 de nave verificate; 0 se termină după momentul limită al navei; 0 încep înainte de începutul cererii.**
- 🧮 Verificare de scurgere (leakage): dacă PR-AUC pe test > 0,95 (`LEAK_AP`) sau o singură trăsătură separă clasele aproape perfect (AUC > 0,98, `LEAK_SINGLE_AUC`) sau un eveniment stocat se termină după data limită, `train` scrie „POSSIBLE LEAKAGE, STOP AND INSPECT” și iese cu codul 3. Testul `test_planted_leak_exits_3`. Rezultat pe datele reale: 0 avertismente.

## 6. Model

- 🧮 Referință (baseline): ordonare numai după golurile AIS din lume la 30 de zile (`gaps_world_per30`, `model.BASELINE_FEATURE`). Golurile din regiune sunt zero pentru toate navele.
- 🧮 Modelul principal: regresie logistică (scikit-learn `LogisticRegression`) pe trăsături standardizate, după `log1p` pe numere, ore și rate (nu pe `share_port_visits_ru`), `class_weight="balanced"`, penalizare L2, `max_iter=5000`, `random_state = 0` (`model.fit`, `RANDOM_STATE`). Scalarea (medie, abatere) se potrivește pe antrenare; o trăsătură constantă primește abatere 1 (`model.py`).
- ❓ `DEFAULT_C = 1.0` (`model.py`). Alegere provizorie.
- 🧮 Coeficienții modelului salvat (trăsături standardizate, `no_region_volume`, raport): `share_port_visits_ru` +0,53; `gaps_world_per30` −0,55; `gap_hours_world_per30` +0,34; `loitering_world_per30` +0,11; `loitering_hours_world_per30` +0,46; `port_visits_ru_world_per30` +0,47; `n_identities` −0,38; `n_flags` +0,94; `n_names` +0,44. Cel mai mare coeficient este `n_flags`.
- 🧮 `HistGradientBoostingClassifier` este doar comparație, pe o împărțire de validare din antrenare (`val_fraction = 0.25`, n = 290). AP pe validare: logistic 0,561, boosting 0,543; boosting ar fi „câștigat clar” doar cu `BOOSTING_MARGIN = 0.05` peste logistică, deci modelul salvat rămâne logistic. Boosting nu se poate salva fără pickle și nu are coeficienți de explicat.
- 🧮 Modelul se salvează ca JSON (`runs/risk/model.json`): coeficienți, media și abaterea scalării, numele trăsăturilor, distribuția comparațiilor din antrenare, parametri, date, numere. Fără pickle.
- 🧮 Împărțirea: `DEFAULT_SPLIT = 2026-01-01` (`train.py`, `--split-date`): cohortele cu data limită înainte de 2026 sunt antrenare, cele din 2026 sunt test. O navă apare într-o singură parte (`AssertionError` în `train.prepare`, test `test_split_is_disjoint_and_in_time`). Scalarea, modelul, calibrarea scorului și pragul se potrivesc numai pe antrenare (test `test_changing_test_data_does_not_change_fitted_parts`).

### Scorul 0–100 (calibrarea) și nivelurile

- 🧮 Scorul este percentila valorii de decizie a navei în distribuția comparațiilor din antrenare (`model.percentile_score`). Scor 90 = mai suspectă decât 90 % dintre navele de comparație din antrenare.
- ⚠️ Nu este probabilitatea de a fi sancționată.
- ❓ Pragul de alertă este `DEFAULT_THRESHOLD_SCORE = 90.0` (`evaluate.py`), adică 10 % dintre comparațiile din antrenare sunt peste el (raport: 0,100), fixat din antrenare, înainte de scorarea testului. Pragurile 80 și 95 (`EXTRA_THRESHOLDS`) sunt raportate alături.
- ❓ Cuvintele de nivel (`model.level_words`): ≥ 95 „very high (top 5% vs. comparison vessels)”, ≥ 90 „high (top 10% …)”, ≥ 75 „elevated”, sub 75 „not elevated”. Tăieturile sunt provizorii.
- 🧮 Explicația per navă (`model.explain`): contribuția fiecărei trăsături = coeficient × valoare standardizată. Se afișează primele 3 contribuții **pozitive și cu valoare brută diferită de zero**, în cuvinte, cu valoarea brută (de exemplu „7 AIS gaps, 310 h in total, in 180 days”), plus baza: zile AIS, evenimente folosite, treceri radar (0). Dacă nicio trăsătură nu se califică, ieșirea spune asta în cuvinte (`reasons_note`). Test: `test_zero_input_is_never_a_reason_even_with_negative_coefficient`. Motiv: coeficientul golurilor în lume este negativ, deci „0 goluri” ar fi apărut ca motiv pentru o navă de comparație.
- 🧮 „Date insuficiente” (`INSUFFICIENT_RO` în `score.py`): o navă negăsită în GFW (`not_found`) sau cu mai puțin de `DEFAULT_MIN_AIS_DAYS = 30` zile de AIS în fereastră (`insufficient_data`) primește eticheta „date insuficiente”, niciodată un scor mic. Testul `test_insufficient_data_never_gets_a_score`. În antrenare sunt excluse și numărate separat (`report.json` → `funnel`). ❓ Pragul de 30 de zile este provizoriu.
- 🧮 **În afara populației de antrenare** (`OUT_OF_POPULATION_RO` în `score.py`, de la 2026-11-28): o navă fără niciun eveniment în Marea Neagră în fereastră (`not_in_region`) primește „în afara populației de antrenare: fără activitate în Marea Neagră în fereastră” și **nici un număr**, nici unul marcat. Motiv: fiecare rând de antrenare are cel puțin un eveniment în regiune, deci modelul nu a văzut niciodată o astfel de navă. Teste pe nave sintetice: `test_no_black_sea_event_is_out_of_population_and_gets_no_number`, `test_score_cli_out_of_population_prints_no_number`.
- 🧮 Ieșirea reală, 2026-11-28, pentru o navă listată în pachetul 20 fără eveniment în Marea Neagră în fereastră (una din cele 57; IMO 8862935, `--asof 2026-04-23`, data limită): „Status: în afara populației de antrenare: fără activitate în Marea Neagră în fereastră (outside the training population: …; no score is given)”, bază 0 evenimente folosite.
- 🧮 Sursa datelor la `score --imo`: setul stocat numai dacă îi acoperă fereastra (`fetch_start <= as-of − 180 z` și `as-of <= fetch_end`); altfel API-ul GFW live (cu cache în `data/gfw/`, cere token). `--asof` implicit este azi, după orice fereastră stocată, deci fără `--asof` comanda întreabă mereu API-ul. Ieșirea scrie acum sursa („data: stored dataset” sau „data: GFW API”). Pentru aceeași navă fără `--asof` (2026-11-28, după listare) a mers la API, a găsit evenimente în regiune și a dat un scor, cu avertismentul că include comportament de după listare.

## 7. Rezultate (rularea din 2026-11-28; [`data/10-raport-antrenare.md`](data/10-raport-antrenare.md), `.json`)

### Pâlnia

- 🧮 Pozitive (lista UE): 690 listate → 690 IMO valide → 687 găsite în GFW → 682 cu tip permis → 225 cu eveniment în regiune → 225 cu date suficiente (0 „date insuficiente”) → 200 antrenare, 25 test.
- 🧮 685 față de 682 (numărat 2026-11-28 în `data/gfw/dataset/`): din cele 685 de fișiere de pozitive, 682 au starea `ok` și 3 starea `not_found`. Cele 3 sunt nave listate pe care GFW nu le-a găsit (690 listate − 687 găsite = 3; pachetele 17, 19 și 21), salvate ca fișiere fără identități și fără evenimente. Manifestul numără la „stored” doar navele găsite cu tip permis (682); raportul de antrenare număra toate fișierele (685). Eticheta din raport este acum „stored (files, incl. not-found stubs)”, cu o notă. Comparații: 1.125 de fișiere, toate `ok`.
- 🧮 Comparații: 1.125 stocate → 1.079 cu eveniment în regiune → 1.079 cu date suficiente → 960 antrenare, 119 test.
- 🧮 Navele listate în pachetele de test (20 și 21): **85 listate**; 83 stocate, 1 negăsită în GFW, 2 nestocate (IMO invalid sau tip nepermis); din 82 găsite, **57 fără niciun eveniment în Marea Neagră în cele 180 de zile**, 0 cu AIS insuficient, **25 notate**. Deci 25 din 85 au putut fi notate; ceilalți 60 nu au fost acoperiți.
- 🧮 Setul de test = pachetele 20 și 21: **25 de nave listate + 119 de comparație = 144**; ponderea celor listate este 25/144 = 0,174. Antrenare: 200 + 960 = 1.160 (ponderea 0,172).

### Cele patru seturi de trăsături (aceeași împărțire, C, fereastră, praguri; test, n = 144, 25 pozitive)

| Set | Nr. intrări | PR-AUC test (IÎ 95 %) | P@10 | R@10 | P@25 | R@25 | pozitive peste prag la data limită | comparații peste prag la data limită | pozitive vreodată peste | comparații vreodată peste |
|---|---|---|---|---|---|---|---|---|---|---|
| `all` | 13 | 0,435 (0,253–0,618) | 0,500 | 0,200 | 0,400 | 0,400 | 9/25 | 9/119 | 16/25 | 25/119 |
| `no_region_volume` (salvat) | 9 | 0,346 (0,202–0,558) | 0,500 | 0,200 | 0,320 | 0,320 | 8/25 | 8/119 | 12/25 | 17/119 |
| `identity_only` | 3 | 0,298 (0,183–0,474) | 0,500 | 0,200 | 0,329 | 0,329 | 8/25 | 16/119 | 8/25 | 16/119 |
| `world_only` | 5 | 0,205 (0,126–0,360) | 0,100 | 0,040 | 0,200 | 0,200 | 3/25 | 13/119 | 6/25 | 30/119 |

- 🧮 Prag 90, „vreodată peste” = în oricare dintre cele 27 de date verificate (săptămânal, de la data limită până la 26 de săptămâni înainte).
- ⚠️ Setul `all` e afectat de selecția comparațiilor (secțiunea 4); modelul salvat este `no_region_volume`.

### Referința și cifrele modelului salvat (test, n = 144, 25 pozitive, ponderea 0,174)

- 🧮 Model: PR-AUC 0,346 (0,202–0,558). k = 10: precizie 0,500, recall 0,200. k = 25: 0,320 și 0,320. k = 50: 0,240 și 0,480.
- 🧮 Referința (goluri AIS în lume): PR-AUC 0,174 (0,118–0,236), adică nivelul ordonării întâmplătoare. k = 10: 0,141 și 0,056. k = 25: 0,162 și 0,162. k = 50: 0,169 și 0,338.
- 🧮 Pe antrenare (doar reper, n = 1.160, 200 de pozitive): model 0,581, referință 0,171.
- ⚠️ Precizia este o limită de jos (problema pozitiv-neetichetat). PR-AUC (average precision) pas cu pas la fiecare scor distinct; precizia/recall la k sunt valorile așteptate exacte la ordine aleatoare în interiorul scorurilor egale.

### Pe pachet (modelul salvat, test)

| Pachet | n | pozitive | pondere | PR-AUC (IÎ 95 %) |
|---|---|---|---|---|
| 20 | 77 | 13 | 0,169 | 0,427 (0,215–0,737) |
| 21 | 67 | 12 | 0,179 | 0,276 (0,110–0,494) |

- ⚠️ La pachetul 21 intervalul (0,110–0,494) include ponderea (0,179): luat singur, nu putem spune că modelul bate ordonarea întâmplătoare. La pachetul 20 intervalul începe la 0,215, peste pondere 0,169.

### Testul de permutare (modelul salvat)

- 🧮 Etichetele de antrenare amestecate în fiecare cohortă, modelul refăcut, PR-AUC pe test notat; 200 de permutări. PR-AUC real 0,346; media permutărilor 0,201, percentila 95: 0,318, maximul 0,380; 2 permutări ≥ real; **p = 0,0149**.

### Avertizare timpurie (modelul salvat; prag fixat din antrenare, înainte de a vedea testul)

- 🧮 Date verificate: în fiecare săptămână de la data limită până la 26 de săptămâni înainte (27 de date), cu numai cele 180 de zile dinaintea fiecărei date. Comparațiile sunt notate la data limită a cohortei lor minus aceleași decalaje. „Susținut” = prima dată de la care nava rămâne peste prag la fiecare dată verificată de după, până la data limită (cere să fie peste prag la data limită). O săptămână în care nava nu poate fi notată contează ca „sub prag” și rupe seria, la pozitive și la comparații la fel. Un avans de w săptămâni înseamnă între w și w+1; la 26 este cenzurat („≥ 26”). Pentru pitch folosim definiția „susținut” la pragul 90 (declarat înainte de scorarea testului); 80 și 95 sunt arătate ca să se poată verifica alegerea.

| Prag | pozitive peste prag la data limită | comparații peste prag la data limită | precizie la prag (🧮 pozitive / (pozitive + comparații)) | pozitive vreodată peste (26 s) | comparații vreodată peste (26 s) | avans susținut la pozitive, săptămâni: mediană (q1–q3) | avans susținut mediu la comparații |
|---|---|---|---|---|---|---|---|
| 80 | 11/25 | 22/119 | 11/33 | 16/25 | 31/119 | 18 (9–23,5), n = 11, cenzurate 2 | 20 |
| 90 | 8/25 | 8/119 | 8/16 | 12/25 | 17/119 | 16 (11,5–23,75), n = 8, cenzurate 2 | 16 |
| 95 | 7/25 | 5/119 | 7/12 | 10/25 | 12/119 | 11 (5–17,5), n = 7, cenzurate 1 | 14 |

- 🧮 Referința (goluri AIS în lume), la toate cele trei praguri: 0/25 pozitive și 2/119 comparații peste prag la data limită; 1/25 pozitive și 4/119 comparații vreodată peste; niciun avans susținut la pozitive (n = 0).
- 🧮 Avansurile susținute la pozitive, prag 90 (n = 8): [6,7): 1, [10,11): 1, [12,13): 1, [15,16): 1, [17,18): 1, [23,24): 1, ≥ 26: 2.
- ⚠️ Mediana avansului este aceeași la comparațiile semnalate (16 săptămâni la pragul 90) ca la pozitive, deci avansul nu separă clasele.

### De ce avansul arată la fel la ambele clase (modelul salvat, prag 90, test)

Navele peste prag la data limită: 8 pozitive și 8 comparații. Comparăm scorul de la 26 de săptămâni înainte cu cel de la data limită (raport, secțiunea „Score dynamics”).

- 🧮 Comparații semnalate: scorul se mișcă puțin, mediana schimbării absolute 4,7 puncte (maxim 22,9; n = 7 notabile la 26 de săptămâni din 8). La 7 din 8, cele trei numere de identitate sunt identice la 26 de săptămâni și la data limită.
- 🧮 Pozitive semnalate: mediana schimbării 15,9 puncte (maxim 42,7; n = 5 notabile la 26 de săptămâni din 8; celelalte 3 nu puteau fi notate atunci). Numerele de identitate sunt identice la 3 din 8.
- 🧮 Partea identității: suma contribuțiilor celor trei intrări de identitate (coeficient × valoare standardizată) împărțită la suma contribuțiilor tuturor intrărilor, la data limită (față de o navă medie din antrenare; totalul a fost pozitiv la toate 16). Mediana: 0,63 (0,40–0,84) la pozitive, 0,67 (0,02–0,92) la comparații. Deci aproximativ două treimi din „peste medie” vin din identitate, la ambele clase.
- ⚠️ Concluzie: la comparații scorul e aproape fix pe 26 de săptămâni, pentru că vine mai ales din numere de identitate cumulate pe viață (secțiunea 5). O comparație semnalată la data limită era deci semnalată și cu luni înainte; de aici același avans median. La pozitive scorul se schimbă mai mult (schimbare absolută, fără semn), dar pe doar 5 nave.
- ⚠️ Avansul este tăiat la 26 de săptămâni de felul evaluării (`DEFAULT_OFFSETS_WEEKS` 0–26); „≥ 26” nu înseamnă 26.

### Sensibilitate: tipul navei (rulare separată, nu modelul salvat)

Întrebarea: separă modelul doar petrolierele (`OTHER_NON_FISHING`) de cargouri (`CARGO`)? Am refăcut totul cu ambele clase restrânse la `OTHER_NON_FISHING` înainte de împărțire (`python -m shadowaudit.risk.train --only-types OTHER_NON_FISHING --out-dir runs/risk/sens_onf`; aceeași rulare se face automat în `runs/risk/sens_onf/` la `train`). Același set de trăsături, C, fereastră, împărțire și regulă de prag; scorul 90 e recalibrat pe comparațiile de antrenare ale acestei rulări. Nimic din modelul salvat nu s-a schimbat (`model.json` identic octet cu octet).

| Rulare | antrenare n (pozitive) | test n | pozitive test | pondere | PR-AUC test (IÎ 95 %) | referință | pozitive peste 90 | comparații peste 90 | p permutare |
|---|---|---|---|---|---|---|---|---|---|
| modelul salvat (CARGO + OTHER_NON_FISHING) | 1.160 (200) | 144 | 25 | 0,174 | 0,346 (0,202–0,558) | 0,174 | 8/25 | 8/119 | 0,0149 |
| doar `OTHER_NON_FISHING` | 452 (177) | 56 | 19 | 0,339 | 0,747 (0,557–0,891) | 0,339 | 9/19 | 1/37 | 0,0050 |

- 🧮 Rezultatul **se menține**: pe nave de același tip GFW, PR-AUC 0,747 față de ponderea 0,339 (n = 56). Cele două PR-AUC (0,747 și 0,346) nu se compară direct, pentru că ponderile diferă. Testul de permutare: 0 din 200 de permutări ≥ real, media permutărilor 0,394, percentila 95: 0,569; p = 0,0050 este cea mai mică valoare posibilă cu 200 de permutări.
- 🧮 Modelul salvat (nerefăcut), pe rândurile de test `OTHER_NON_FISHING`: 7 din 19 pozitive și 1 din 37 comparații peste 90. Pe rândurile `CARGO`: 1 din 6 pozitive și 7 din 82 comparații.
- ⚠️ Deci modelul nu separă doar tipurile. Cifrele principale (8 din 25 față de 8 din 119) sunt însă pe un set cu tipuri dezechilibrate; cu n = 8 alarme false nu putem spune de ce sunt mai ales `CARGO`. `OTHER_NON_FISHING` cuprinde și alte nave decât petrolierele (GFW nu are tipul „tanker”, secțiunea 3), iar comparațiile nu sunt potrivite pe `geartype`. Set mic (19 pozitive), intervale largi. Nu înlocuim modelul salvat cu această rulare: ar fi o alegere făcută după ce am văzut testul.

### Propoziția rezumat generată de raport (tradusă fidel)

⚠️ Rezervă la săptămâni (vezi mai sus): comparațiile semnalate au același avans median (16), scorul lor aproape nu se mișcă, iar 26 de săptămâni este plafonul evaluării.

> Din cele 25 de nave sancționate în 2026 pe care le-am putut nota (din 85 listate; din celelalte 60, 57 nu au activitate în Marea Neagră în GFW în cele 180 de zile dinaintea listării, 1 nu a fost găsită în GFW, 2 nu sunt de un tip de navă permis sau nu au IMO valid), 8 erau peste pragul de alertă (scor 90) în ziua dinaintea listării și fuseseră peste el continuu o mediană de 16 săptămâni; la același prag, 8 din cele 119 nave de comparație au fost semnalate și ele.

## 8. Ce putem spune la pitch și ce NU

### Putem spune

- 🧮 **Cifra pentru pitch: „8 din 25 față de 8 din 119”.** Pe navele sancționate în 2026 (pachetele 20 și 21) care au avut activitate în Marea Neagră în GFW (25 din 85 listate), modelul antrenat numai pe pachetele din 2024–2025 a pus 8 peste pragul de alertă (scor 90) în ziua dinaintea listării. La același prag, 8 din 119 nave de comparație au fost semnalate și ele. Deci o alertă la acest prag a fost corectă în jumătate din cazuri pe acest set de test (8 din 16), față de o pondere de bază de 25 din 144 (0,174).
- ⚠️ Săptămânile se pot cita doar cu rezerva lor: pozitivele semnalate au stat peste prag o mediană de 16 săptămâni (q1–q3: 11,5–23,75; n = 8; 2 cenzurate), dar comparațiile semnalate au **același** avans median (16), scorul se schimbă încet (mediana schimbării pe 26 de săptămâni: 4,7 puncte la comparații, 15,9 la pozitive) și avansul e tăiat la 26 de săptămâni de evaluare (secțiunea 7).
- 🧮 Tipul navei: pe nave de același tip GFW (`OTHER_NON_FISHING`), rezultatul se menține: PR-AUC 0,747 (0,557–0,891) față de ponderea 0,339, n = 56, 9 din 19 pozitive și 1 din 37 comparații peste 90, p = 0,0050. Deci modelul nu separă doar petrolierele de cargouri. Modelul salvat, pe rândurile de test `OTHER_NON_FISHING`: 7 din 19 pozitive față de 1 din 37 comparații; pe `CARGO`: 1 din 6 față de 7 din 82 (secțiunea 7).
- 🧮 PR-AUC pe test 0,346 (IÎ 95 % 0,202–0,558) față de 0,174 la ordonare întâmplătoare (n = 144); permutare p = 0,0149 (200 de permutări).
- 🧮 Recall la prag: 32 % (8 din 25). Set de test mic, intervale largi: un rezultat de prototip, de repetat cu un grup de comparație mai mare și cu alte regiuni.
- ⚠️ Ce este semnalul de fapt: în mare parte schimbări de identitate (pavilioane, nume) și ponderea vizitelor în porturi rusești. Modelul cu doar identitate ajunge singur la PR-AUC 0,298 (0,183–0,474). Asta e aproape de ce urmărește deja un analist uman și este mărimea cinstită a rezultatului.
- ⚠️ Stare actuală: ponderile scrise de mână din `shadowaudit/events.py` (+40, +35, …) **nu sunt înlocuite** de acest model în produs. Scorul învățat este un modul separat, experimental (`shadowaudit/risk/`). Semnalele radar nu sunt în el (`radar_passes = 0`).

### NU spunem

- Că „prezicem sancțiuni”.
- Nicio cifră fără n-ul ei.
- „Săptămâni de avertizare” ca și cum ar separa clasele: comparațiile semnalate au aceeași mediană de avans (16 săptămâni la pragul 90), scorul lor aproape nu se mișcă pe 26 de săptămâni (identitate cumulată pe viață), iar 26 este plafonul evaluării.
- Un scor pentru o navă fără activitate în Marea Neagră în fereastră: e în afara populației de antrenare și `score` nu dă număr.
- Că golurile AIS conduc scorul: referința pe numărul de goluri este la nivelul întâmplării (PR-AUC 0,174), iar în dreptunghiul Mării Negre nu apare niciun gol GFW (în rândurile de antrenare, n_gaps = 0 la toate cele 200 + 960 de nave; secțiunea 5).
- Că funcționează pe pachetul 21 luat singur: PR-AUC 0,276 (0,110–0,494), n = 67, 12 pozitive, ponderea 0,179; intervalul include ponderea. (Pachetul 20: 0,427 (0,215–0,737), n = 77, 13 pozitive, ponderea 0,169.)
- Că cele 60 de nave listate în 2026 care nu au fost notate au fost acoperite: 57 nu au activitate în Marea Neagră în GFW în fereastră, 1 nu a fost găsită, 2 nu au IMO valid sau tip permis.

## 9. Limite

- ⚠️ Set de test mic (25 de pozitive, 119 comparații, 2 pachete) și intervale largi. Rezultatul depinde de pachetul 20.
- 🧮 Doar 225 din 690 de nave listate vreodată au un eveniment în Marea Neagră în GFW în fereastra lor (pâlnia, secțiunea 7); restul nu pot fi notate. În test, 25 din 85.
- ⚠️ Ponderea de bază din test (0,174) este aleasă de noi prin 5 comparații pe pozitiv, nu este rata reală din flotă. „Jumătate din alerte corecte” nu se transferă la o flotă reală.
- ⚠️ Problema pozitiv-neetichetat și părtinirea de selecție a comparațiilor (secțiunea 4).
- ⚠️ Semnalul principal este identitatea (pavilioane, nume), care se schimbă și din motive fără legătură cu sancțiunile.
- ⚠️ Golurile AIS „probabil intenționate” din GFW cer cel puțin 12 ore și un început la cel puțin 50 de mile marine de țărm ([data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats)). Lângă Varna ele nu pot apărea. 🧮 În dreptunghi nu a apărut niciun gol AIS (secțiunea 5).
- ⚠️ 0 întâlniri GFW pentru 29 de nave listate: indiciu că transferurile ship-to-ship dintre petroliere lipsesc din setul de întâlniri, nu o dovadă.
- 🧮 Trăsăturile radar nu sunt incluse (`radar_passes = 0`).
- ⚠️ Tipurile sunt dezechilibrate între clase (pozitive mai ales `OTHER_NON_FISHING`, comparații mai ales `CARGO`, secțiunea 4); rularea de sensibilitate arată că semnalul rămâne în interiorul unui tip; 7 din cele 8 alarme false ale modelului salvat sunt `CARGO` (din 82 de comparații `CARGO`), n mic (secțiunea 7).
- ⚠️ Poarta „date insuficiente” nu se declanșează (0 din 1.304), pentru că `ais_days` este o limită de sus (secțiunea 5).
- ⚠️ Termenii API GFW interzic „derivative products from the API” (2.E); nu știm dacă un model antrenat intră aici (secțiunea 3, întrebarea 36).
- ❓ Lista UE poate veni după listările SUA/UK; nu am verificat.
- ⚠️ Datele GFW sunt CC BY-NC 4.0, doar uz necomercial; rapoartele poartă „Powered by Global Fishing Watch”. Token-ul GFW nu este setat pe server (nefăcut); modulul nu rulează pe site.
- ⚠️ PR-AUC și precizie/recall la k în loc de acuratețe, pentru că cu puține pozitive acuratețea răsplătește „nimeni nu e suspect”; graficul precizie-recall este mai informativ pe date dezechilibrate: [Saito și Rehmsmeier, PLoS ONE 2015](https://doi.org/10.1371/journal.pone.0118432), sursă neverificată de noi (nu am deschis DOI-ul). Definiția average precision: [scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html), link neverificat de noi.

## 10. Cum reproduci

Din rădăcina repo-ului, cu `.venv` activ. Pașii care apelează GFW cer `GFW_API_TOKEN` în `.env.local` (gitignored; token de la https://globalfishingwatch.org/our-apis/tokens). Testele rulează offline.

```bash
# 1. lista UE (rețea: depozitul CELLAR; documentele se salvează în cache/eurlex/)
python -m shadowaudit.risk.sanctions

# 2. sondaj de 20 de nave înainte de descărcarea completă (scrie runs/risk/probe.json)
python -m shadowaudit.risk.probe --n 20

# 3. setul, cu opțiunile folosite pe 2026-11-28 (2.278 de cereri, 2.077,2 s)
python -m shadowaudit.risk.dataset --allowed-types OTHER_NON_FISHING,CARGO --controls-per-positive 5 --max-requests 15000

# 4. antrenare + raport (runs/risk/model.json, report.md, report.json; rândurile per navă
#    în report_vessels.json; sensibilitatea doar OTHER_NON_FISHING în runs/risk/sens_onf/)
python -m shadowaudit.risk.train
#    raportul agregat publicat: cp runs/risk/report.{md,json} research/data/ (10-raport-antrenare.*)

# 5. scor pentru o navă („date insuficiente” sau „în afara populației de antrenare” când nu poate
#    nota); cu --asof în fereastra stocată nu cere rețea, fără --asof întreabă API-ul GFW
python -m shadowaudit.risk.score --imo <IMO> [--asof YYYY-MM-DD]
```

- 🧮 Setul se scrie în `data/gfw/dataset/` (gitignored); fiecare navă terminată se salvează imediat în `vessels/<rol>_<imo>.json`, o a doua rulare le sare. Bugetul de cereri se verifică înainte de fiecare grup și poate fi depășit cu câteva cereri. `--packages 14th` construiește o singură cohortă.
- 🧮 Fără set pe disc, `train` spune ce lipsește și iese cu codul 2. Parametrii implicit ai `train` sunt cei din secțiunea 11.
- ⚠️ `score` refuză un model antrenat pe date sintetice pentru un IMO real valid și avertizează dacă data cerută e după listarea UE a navei.
- 🧮 Testele: `python -m pytest -q`.

## 11. Parametri provizorii

Toți sunt ❓ „de discutat cu mentorul”.

| Nume | Valoare | Fișier | De ce e provizoriu |
|---|---|---|---|
| Regiunea `REGION_BBOX` | (27,0; 40,9; 42,0; 47,4) | `features.py` | fără sursă; prinde și uscat și Bosforul |
| Fereastra `DEFAULT_WINDOW_DAYS` | 180 de zile | `features.py` | aleasă de noi, netestată pe alte valori |
| `DEFAULT_MIN_AIS_DAYS` | 30 | `features.py` | aleasă de noi; limită de sus (golurile nu scad zilele) |
| Data limită | `oj_date`, 00:00 UTC | `features.as_instant`, `dataset.listings` | prima dată publică, dar nu neapărat prima zi în care s-a aflat |
| Tipuri permise | `OTHER_NON_FISHING,CARGO` (CLI) | `dataset.py` (`--allowed-types`) | regula de 90 % dă doar `OTHER_NON_FISHING`; CARGO adăugat de noi |
| `DEFAULT_TYPE_COVERAGE` | 0,90 | `dataset.py` | prag ales de noi |
| Comparații per pozitiv | 5 în rularea reală (implicit 3, `DEFAULT_CONTROLS_PER_POSITIVE`) | `dataset.py` | limitat de timp; stabilește ponderea de bază din test |
| Perioade de găsire a comparațiilor | 4 × 7 zile (`DEFAULT_PERIODS`, `DEFAULT_PERIOD_DAYS`) | `dataset.py` | introduc părtinirea de selecție |
| Împărțirea `DEFAULT_SPLIT` | 2026-01-01 | `train.py` | lasă doar 2 pachete la test |
| `DEFAULT_C` | 1,0 | `model.py` | netestat |
| Set de trăsături implicit | `no_region_volume` | `features.py` | ales din cauza selecției comparațiilor, nu dintr-o validare |
| Tipuri la sensibilitate `DEFAULT_SENSITIVITY_TYPES` | `OTHER_NON_FISHING` (`--sensitivity-types`; `--only-types` implicit oprit) | `train.py` | doar verificare, nu schimbă modelul salvat |
| `val_fraction`, `BOOSTING_MARGIN` | 0,25; 0,05 | `model.py` | doar pentru comparația cu boosting |
| Pragul de alertă `DEFAULT_THRESHOLD_SCORE` | 90,0 (alături 80 și 95) | `evaluate.py` | 10 % dintre comparațiile de antrenare; nu e optimizat |
| Cuvinte de nivel `level_words` | 95, 90, 75 | `model.py` | tăieturi alese de noi |
| Date de avertizare `DEFAULT_OFFSETS_WEEKS` | 0–26, în fiecare săptămână (`DEFAULT_LOOKBACK_WEEKS = 26`) | `evaluate.py`, `dataset.py` | alegere a noastră |
| `N_BOOT`, `N_PERM` | 1000; 200 | `evaluate.py`, `train.py` | alese pentru timp |
| Sămânța `seed` | 0 | `dataset.py`, `train.py`, `model.py` | doar un eșantion fix; alt seed poate da alte comparații |

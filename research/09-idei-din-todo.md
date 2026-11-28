# 09: Ideile planificate (din `TODO.md`): ce le susține

Pentru fiecare: ce susține ideea cu sursă și ce nu are încă sursă.

## Detecții forensice

### Reguli AIS: goluri > 30 min, salturi imposibile, staționare suspectă
- ✅ Golurile AIS ca indicator: Galdelli et al. 2021 le folosesc lângă zonele protejate ([link](https://consensus.app/papers/details/w:cb5e8e12-046f-42dc-914d-6cd141d6fbaf/?utm_source=claude_code)). Welch et al. 2022 (Science Advances) au găsit peste 55.000 de dezactivări intenționate suspectate ([UCSC](https://news.ucsc.edu/2022/11/unseen-fishing.html)).
- ✅ Pragul de 30 de minute: o navă Clasa A ancorată raportează la 3 minute, iar în mers mai des ([ITU-R M.1371](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-4-201004-S!!PDF-E.pdf)). Deci 30 de minute de tăcere, cu recepție bună, e anormal.
- ⚠️ Global Fishing Watch are o definiție proprie a „gap event-ului”, cu prag de timp și condiții de acoperire. **N-am extras pragul exact** din metodologie. ❓ Dacă vrem să spunem „la fel ca GFW”, trebuie citită secțiunea de metode (DOI 10.1126/sciadv.abq2109).
- ⚠️ Un gol poate fi și din acoperirea receptorilor, nu din intenție. GFW face explicit distincția ([UCSC](https://news.ucsc.edu/2022/11/unseen-fishing.html)).
- ❓ „Salturi imposibile” și „staționare suspectă”: n-am o sursă cu praguri. Trebuie definite de noi și argumentate (de exemplu, viteza implicată mai mare decât viteza maximă plauzibilă a tipului de navă).

### Ship-to-ship: două ținte la < 400 m în larg, cel puțin una fără AIS, în afara ancorajelor
- ✅ Transferurile STS întunecate, cu AIS-ul oprit, durează de la câteva ore la o zi ([Kpler](https://www.kpler.com/zh/blog/dark-sts-transfers-compliance-risk)), deci pot apărea într-o imagine radar.
- ❓ **Pragul de 400 m nu are sursă.** Nici rezoluția: la 20×22 m, două nave lipite pot ieși ca o singură țintă. În acest caz lungimea estimată ar fi neobișnuit de mare (o țintă de 400 m e chiar `max_len_m`). Trebuie testat.
- ❓ Măștile de ancoraj: de unde le luăm? Hărțile nautice nu sunt deschise. Posibil din istoricul AIS (unde stau navele cu viteză 0).

### Zone de bruiaj GNSS: multe nave cu anomalii în aceeași zonă, în același timp
- ✅ Principiul e documentat: interferența GNSS afectează regiuni întregi, pe când spoofing-ul AIS e un act la nivel de navă individuală. Kpler le distinge tocmai după cât de multe nave sunt afectate deodată ([Kpler](https://www.kpler.com/whitepapers/false-positions-at-sea-distinguishing-ais-spoofing-from-gnss-interference)).
- ✅ SeaSpoofFinder face exact asta din AIS, inclusiv pe Marea Neagră ([arXiv 2602.16257](https://arxiv.org/html/2602.16257v1)).
- ✅ Argumentul nostru: radarul e independent de GNSS, deci poate confirma unde e *de fapt* nava.

### Infrastructură critică: cabluri, conducte, platforme + alertă la staționare
- ✅ Context: Finlanda a arestat un tanc suspectat de sabotarea cablurilor submarine din Marea Baltică. Mai multe țări occidentale au convenit să „perturbe și descurajeze” flota-umbră după mai multe tăieri de cabluri ([IBA](https://www.ibanet.org/Russia-shadow-fleet-a-growing-threat), [Greenpeace](https://www.greenpeace.de/publikationen/250317_investigation_shadow_fleet.pdf)).
- ❓ **Datele despre traseele cablurilor și conductelor din Marea Neagră:** TODO-ul menționează EMODnet, TeleGeography și OSM, dar n-am verificat ce acoperă fiecare pentru zona Varna–Constanța.
- ❓ Incidentul din Baltica e un caz cunoscut. **N-am o sursă pentru un incident similar în Marea Neagră.**

## Scor, istoric, dosar

### Motor de scor 0–100, „cu ponderile din README”
- ❓ **Ponderile nu sunt în README-ul din repo.** TODO-ul pomenește `ShadowAudit_README.md`, care **nu există în repo**. Nu pot verifica sau argumenta ponderile până nu le văd.
- ✅ Precedent: EMSA dă fiecărei detecții un scor de încredere 1–100 ([EMSA](https://emsa.europa.eu/csn-menu.html)). Scara în sine e standard în domeniu.

### AI: scor învățat din lista de sancțiuni UE

Ales de echipă pe 2026-11-28 ca direcția de AI a proiectului (vezi `TODO.md`).

**Ideea:** ponderile scorului (+40, +35, +45…) nu au sursă (vezi mai sus). În locul lor antrenăm un model care învață ce comportament aveau navele **înainte** să fie sancționate de UE. Apoi verificăm dacă modelul le-ar fi marcat la timp.

**Întrebarea la care răspunde, pentru pitch:** „Dacă ShadowAudit rula anul trecut, ar fi marcat navele pe care UE le-a sancționat ulterior? Cu câte săptămâni înainte?” Asta transformă produsul din audit al trecutului în avertisment timpuriu, adică „anticipate” din Challenge #3.

#### Ce o susține
- ✅ **Există etichete publice, cu dată.** UE publică navele sancționate pe pachete. Pachetul 20 (23 apr 2026) a ajuns la 632 de nave, pachetul 21 (23 iul 2026) la peste 670 ([Comisia Europeană](https://finance.ec.europa.eu/news/eu-adopts-20th-package-sanctions-against-russia-2026-04-23_en), [Consiliul UE](https://www.consilium.europa.eu/en/press/press-releases/2026/07/23/21st-package-of-sanctions-eu-hits-russian-energy-financial-services-and-crypto-hard/); detalii în [07](07-problema-si-piata.md)). Pentru că listele vin în pachete succesive, se poate face o separare naturală în timp: antrenăm pe pachetele vechi și testăm pe cele noi.
- ✅ **Comportamentul e măsurabil.** Navele legate de Rusia au de peste șase ori mai multe goluri AIS decât un grup de comparație european, iar aproximativ 16.000 dintre goluri sunt în Marea Neagră ([FTM](https://www.ftm.eu/articles/switching-ais-off-shadow-fleet-going-even-darker), pe date GFW; vezi [07](07-problema-si-piata.md)). Deci caracteristicile alese separă, cel puțin statistic, cele două grupuri.
- ✅ **Rezolvă o gaură existentă:** ponderile ❓ din „Motor de scor” de mai sus.

#### Riscuri (de spus deschis și de discutat cu mentorul)
- ❓ **Lipsesc datele istorice.** aisstream.io e doar live, deci nu avem AIS din trecut. Fără AIS istoric pentru navele sancționate, modelul nu se poate antrena. Sursa candidată e API-ul Global Fishing Watch. **N-am verificat accesul, acoperirea în Marea Neagră sau termenii de utilizare.** E blocantul principal.
- ⚠️ **Scurgeri de date din viitor (data leakage).** Navele își schimbă comportamentul *după* sancționare: pavilion, nume, rute. Caracteristicile se calculează strict din datele de dinainte de data listării. Altfel modelul „ghicește” sancțiunea din efectele ei, iar cifra din pitch e falsă.
- ⚠️ **Etichetele sunt incomplete.** Navele care nu sunt pe listă nu sunt neapărat curate, pentru că UE nu le-a prins pe toate. Asta e o problemă de clasificare doar cu exemple pozitive și neetichetate (positive-unlabeled). ❓ Metoda potrivită o întrebăm pe mentor.
- ⚠️ **Dezechilibru puternic:** câteva sute de nave sancționate față de mii de nave normale. Acuratețea simplă e înșelătoare. ❓ Metrica (precision@k, PR-AUC etc.) o alegem cu mentorul.
- ⚠️ **Lista UE e politică, nu doar comportamentală.** Unele nave sunt listate pentru proprietar sau pentru marfă, nu pentru ce fac pe mare. Modelul învață „seamănă cu navele listate”, nu „face ceva ilegal”. Formularea din pitch rămâne „indicator de risc”.
- ⚠️ **Radarul acoperă puțin istoric.** Avem ~2,3 treceri pe săptămână peste Varna ([01](01-sentinel1-date.md)), iar o navă sancționată poate să nu fi trecut niciodată prin zona noastră. ❓ Probabil la început caracteristicile vin mai mult din AIS, iar cele radar se adaugă unde există.
- ❓ **Explicabilitatea:** o bancă nu acceptă o cutie neagră. Pentru fiecare scor trebuie să arătăm ce l-a urcat. Metoda (de exemplu SHAP sau un model simplu, interpretabil) o alegem cu mentorul.

#### Sursa de AIS istoric: Global Fishing Watch API v3 (verificat pe 2026-11-28)
Surse: [Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events), [Get all events](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events/get-all-events), [Data caveats](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/data-caveats), [Licență și limite](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits), [Autentificare](https://globalfishingwatch.org/our-apis/documentation/docs/authentication), [Pagina API](https://globalfishingwatch.org/our-apis/).

**Ce oferă**
- ✅ Evenimente: goluri AIS (*„AIS off (aka GAPs) for all vessel types”*), staționări (*loitering*), vizite în port, întâlniri, plus tipul `DARK_RENDEZVOUS`. Seturile de date: `public-global-gaps-events:latest`, `public-global-loitering-events:latest`, `public-global-port-visits-events:latest`, `public-global-encounters-events:latest`.
- ✅ Filtre: interval de date, ID de navă, regiune sau geometrie GeoJSON (prin POST), tip de navă, pavilion. Identificarea navelor se face prin API-ul de căutare: *„Resolve an MMSI, IMO or name across +40 public vessel registries”*. Acolo afli ID-ul GFW al navei.
- ✅ Token gratuit, emis pe loc, fără expirare, maximum 5 per utilizator. Limitele sunt de 50.000 de cereri pe zi și 1.500.000 pe lună. ❓ N-am verificat sintaxa exactă a căutării după IMO.

**Definiția golului AIS „intenționat”** (flag-ul `gap-intentional-disabling`)
- ✅ GFW înregistrează toate golurile de peste 6 ore, apoi le filtrează pe cele care ar putea fi opriri intenționate: gol de cel puțin **12 ore**, care începe la cel puțin **50 de mile marine de țărm**, într-o zonă cu recepție satelitară de peste 10 poziții pe zi, iar nava a avut cel puțin 14 poziții satelitare în cele 12 ore dinainte.
- ✅ Limitele declarate de GFW: *„Gaps shorter than 12 hours are unreliable due to satellite periodicity.”* și *„Gap events less than 50 nautical miles from shore are unreliable”*. Modelul de recepție se bazează pe date din 2017–2019.
- 🧮 **În zona noastră Varna, flag-ul de gol intenționat nu poate apărea niciodată.** 50 mile marine = 92,6 km. Marginea estică a zonei (`aoi.py`: 28,90° E) e la ~0,95° longitudine de coasta Varnei (~27,95° E), la 43,2° N: 0,95 × 111,32 km × cos(43,2°) ≈ 77 km < 92,6 km. Deci toată zona e la mai puțin de 50 de mile marine de țărm. ⚠️ Pentru antrenarea scorului contează golurile din larg (traseele spre Novorossiisk sau Kerci, centrul Mării Negre), nu cele din fața Varnei.

**Limite pentru proiectul nostru**
- ⚠️ **Tancurile nu sunt un tip separat.** Lista `vesselTypes` are CARGO, CARRIER, BUNKER, NON_FISHING, OTHER etc., dar nu TANKER. ❓ Nu e documentat în ce categorie intră tancurile.
- ⚠️ **Întâlnirile tanc–tanc nu sunt listate explicit.** Singurele perechi cu tancuri sunt FISHING-TANKER și TANKER-FISHING. Există NON_FISHING-NON_FISHING, dar ❓ n-am verificat dacă acoperă transferurile ship-to-ship dintre petroliere. Definiția unei întâlniri: sub 500 m distanță timp de cel puțin 2 ore, cu poziții interpolate.
- ❓ Data de început a istoricului de evenimente și întârzierea datelor nu sunt scrise în paginile citite. Singura dată menționată e metrica de acoperire, calculată din 1 ianuarie 2017.
- ⚠️ GFW avertizează că unele evenimente lipsesc, altele pot fi greșite, iar tipul navei poate fi clasificat greșit.

**Termenii de utilizare: blocant pentru produs, nu pentru hackathon**
- ✅ *„Global Fishing Watch APIs are only available for non-commercial purposes.”* Licența e CC BY-NC 4.0. Pentru uz comercial: *„please contact us”*. Nu există preț public.
- ✅ La înregistrare, utilizatorul trebuie să acționeze pentru *„an organization or entity that supports the sustainable use of ocean resources”*, iar GFW poate respinge contul.
- ✅ Atribuire obligatorie (*„Powered by Global Fishing Watch.”*). Token-ul nu se publică și nu se pune în codul din browser.
- ⚠️ Consecință: pentru un **prototip de hackathon** (cercetare, necomercial) pare acceptabil. ❓ Ca **sursă de date a unui produs plătit** (ShadowAudit vinde abonamente), e nevoie de un acord comercial cu GFW. Pentru pitch, GFW apare ca sursă de validare și antrenare, cu „acord comercial” trecut în roadmap.

#### Întrebări pentru mentor
1. Ce model se potrivește la câteva sute de exemple pozitive și etichete incomplete? Ceva simplu și interpretabil sau gradient boosting + SHAP?
2. Cum construim corect separarea în timp și evităm scurgerile din viitor?
3. Ce metrică raportăm juriului și ce metrică ar convinge o bancă?
4. Cum afișăm incertitudinea când o navă are puține date?
5. Ce sursă de AIS istoric ar recomanda, gratuită și legală?
6. Ce ar critica un expert la abordarea asta?

### Regula „fără date din viitor”
- Logica e corectă: un scor istoric nu trebuie să folosească informații care nu existau la momentul evenimentului. ❓ N-am o sursă externă. E o regulă de design, nu o afirmație factuală.

### Export de dosar (PDF/JSON cu ID-uri de scenă, UTC, disclaimer)
- ✅ ID-ul scenei Sentinel-1 identifică unic imaginea sursă, deci oricine poate descărca aceeași scenă și verifica.
- ❓ Formatul cerut de clienți (bănci, asigurători) nu e documentat. Ar ieși din interviuri.

## Galileo

### Verificator de loguri OSNMA + „credit de până la −20 de puncte”
- ✅ OSNMA e operațional din 24 iulie 2025 ([EUSPA](https://www.euspa.europa.eu/newsroom-events/news/testing-operations-galileo-osnma-service-now-available-users)). Din decembrie 2025, toate camioanele și autobuzele noi înmatriculate în UE trebuie să aibă tahograf inteligent cu OSNMA ([GSC](https://www.gsc-europa.eu/node/7832)). Deci tehnologia e deja impusă prin lege în transportul rutier.
- ✅ Specificația: Galileo OSNMA Service Definition Document v1.0 ([GSC](https://www.gsc-europa.eu/sites/default/files/Galileo-OSNMA-SDD_v1.0.pdf)).
- ❓ **Problema de fond:** AIS-ul nu transportă dovezi OSNMA. Un log OSNMA ar trebui să vină de la un receptor de pe navă, deci de la un client care *vrea* să-și dovedească nevinovăția. Ideea „nava își dovedește poziția și primește credit în scor” e logică, dar **n-am găsit niciun precedent sau standard maritim** pentru așa ceva.
- ❓ **„−20 de puncte” nu are nicio sursă.** E o alegere de design.
- ❓ Ce date de test OSNMA reale folosim? N-am căutat seturi publice de date brute cu OSNMA.

## Idee nouă: nave recomandate și motor de căutare

💬 **Nediscutată în echipă, nu se implementează încă.** Propusă de Matei pe 2026-11-28 (vezi `TODO.md`).

**Ideea:** pe lângă verificarea unei nave anume, aplicația arată și o listă de **nave recomandate**, ordonate după nivelul de siguranță. Companiile o pot folosi ca **motor de căutare**, filtrat după **tipul de marfă** de transportat. Plata ar fi **per navă verificată** sau printr-un **abonament** care dă acces la recomandări.

### Ce o susține
- ✅ Datele pentru tipul navei există deja în cod. `ais/store.py` (pe `hackathon-build`) păstrează pentru fiecare navă `ship_type` și `length_m`.
- ✅ Câmpul de tip din AIS e standardizat de ITU, cu categorii mari: de exemplu 70–79 pentru nave cargo și 80–89 pentru tancuri ([ITU-R M.1371](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-4-201004-S!!PDF-E.pdf)).
- Logica de business: transformă produsul dintr-un instrument de verificare (dacă ai deja o navă) într-unul de căutare (cauți o navă). Asta ar aduce clienți și înainte de semnarea contractului de transport, nu doar după.

### Riscuri și găuri (de discutat înainte de orice cod)
- ❓ **Riscul legal al cuvântului „recomandat” sau „sigur”.** Dacă recomandăm o navă care se dovedește apoi în flota din umbră, clientul ar putea spune că s-a bazat pe noi. Lipsa indicatorilor nu e o dovadă de nevinovăție: satelitul trece de ~2–3 ori pe săptămână ([01](01-sentinel1-date.md)), deci multe evenimente nu sunt văzute. Formulare mai sigură: „fără indicatori de risc în perioada auditată”, cu disclaimer. N-am o sursă juridică, trebuie întrebat cineva care știe.
- ⚠️ **Tipul de marfă din AIS e grosier.** Spune „tanc” sau „cargo”, nu „tanc chimic” vs. „petrolier”, capacitatea (DWT) sau certificările. Pentru o potrivire reală cu marfa e nevoie de date de registru. ❓ N-am verificat ce sursă de registru am putea folosi legal (acces, termeni de utilizare comercială).
- ❓ **Navele fără istoric.** O navă pe care n-am văzut-o niciodată pe radar nu are scor mic, ci niciun scor. Trebuie arătat altfel decât o navă „curată”.
- ❓ **Schimbă clientul și concurența.** Un motor de căutare de nave concurează cu brokerii maritimi și platformele de navlosire, nu doar cu Windward. N-am cercetat piața asta.
- ❓ **Prețul:** plată per navă sau abonament? Nicio sursă, nicio cifră. Trebuie interviuri cu clienți ([intrebari-deschise.md](intrebari-deschise.md), întrebarea 13).
- ❓ **Regula datelor sintetice** (din `AGENTS.md`): în demo, „navele recomandate” trebuie să fie tot sintetice (IMO invalid). Altfel recomandăm, chiar și pozitiv, nave reale pe baza unor date inventate.

## API și web
Fără afirmații factuale de verificat. Sunt decizii tehnice: FastAPI, `deploy/start.sh`, stack-ul de frontend.

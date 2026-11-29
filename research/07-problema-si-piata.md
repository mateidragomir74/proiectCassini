# 07: E o problemă reală? Cine mai face asta?

## Flota-umbră și sancțiunile UE

- ✅ **Pachetul 20** (23 aprilie 2026): 46 de nave adăugate și 11 scoase de pe listă, **632 în total** ([Comisia Europeană](https://finance.ec.europa.eu/news/eu-adopts-20th-package-sanctions-against-russia-2026-04-23_en)).
- ✅ **Pachetul 21** (23 iulie 2026): încă 41 de nave, deci **peste 670 în total** (Skuld dă 673). Criteriile au fost extinse și la navele care sprijină flota-umbră, de exemplu tancurile care o alimentează cu combustibil (bunkering) ([Consiliul UE](https://www.consilium.europa.eu/en/press/press-releases/2026/07/23/21st-package-of-sanctions-eu-hits-russian-energy-financial-services-and-crypto-hard/), [Skuld](https://www.skuld.com/topics/legal/sanctions/russia/eu-sanctions-21st-sanctions-package-against-russia/), [Gard](https://www.gard.no/en/circulars/07-2026-eu-sanctions-21st-sanctions-package-against-russia/)).
- ✅ **Pachetul 22** (*propus* pe 23 noiembrie 2026, **neadoptat**): peste 70 de nave în plus și interdicția pentru tancurile asigurate în Rusia ([Container News](https://container-news.com/eu-targets-shadow-fleet-and-russian-insured-tankers-in-new-sanctions-package/)).
- ✅ Tactici descrise public: tancurile din flota-umbră își falsifică pozițiile AIS, iar transferurile ship-to-ship „întunecate” se fac cu transponderele oprite și pot dura de la câteva ore la o zi întreagă ([Kpler: Dark STS](https://www.kpler.com/zh/blog/dark-sts-transfers-compliance-risk), [CIL NUS: Guide to Tracking Dark Fleet 2025](https://cil.nus.edu.sg/wp-content/uploads/2025/02/CIL-Guide-to-Tracking-Dark-Fleet-2025.pdf)).
  - Consecință pentru noi: o trecere Sentinel-1 e o fotografie de moment, deci prinde un transfer doar dacă acesta e în desfășurare chiar atunci. Cu cât transferul durează mai mult, cu atât șansa să-l prindă e mai mare. ❓ N-am calculat probabilitatea pentru numărul nostru de treceri pe săptămână.

## Cazuri concrete în Marea Neagră (folosite în `pitch/01_problema_exista.md`)

### Cazul de bază: 4 tancuri cu poziții false, absente pe Sentinel-1 (2023)
Sursa: Bjorn Bergman (SkyTruth / Global Fishing Watch), *„Tankers Falsify AIS Tracking Positions to Hide Entry into Russian Black Sea Ports”*, publicat de SkyTruth pe 31 mai 2023, republicat de GFW ([GFW](https://globalfishingwatch.org/article/tankers-falsify-ais-tracking-positions-to-hide-entry-into-russian-black-sea-ports/)). E analiza originală a autorilor, deci sursă primară.

- ✅ Patru tancuri au intrat în Marea Neagră prin Bosfor și au transmis piste AIS false în vestul Mării Negre. Pozițiile lor reale erau lângă strâmtoarea Kerci, la ~400 de mile nord-est.
- ✅ **GINZA** (176 m, Liberia): peste 12.000 de poziții AIS false între 18 ian și 5 mar 2023, recepționate de o antenă din Kerci. Imaginile Planet o arată la cheiul din Taman pe 9–11 feb.
- ✅ **TIVY GOLD** (176 m, Liberia): poziții false lângă Burgas între 18 feb și 6 apr 2023. Pe 25–27 mar era la dana 5 a terminalului de cereale din Taman.
- ✅ **KATSUYAMA** (186 m, Insulele Marshall): poziții false lângă coasta bulgară între 5 mar și 10 apr 2023. Era la dana 5 din Taman până pe 15 apr și a livrat apoi 34.500 t de ulei de floarea-soarelui la Kandla, India (5 mai).
- ✅ **LOURA B** (183 m, Barbados, fostă VIVIANA, redenumită pe 10 apr 2023): „ancorată” la ~40 mile de România între 25 apr și 6 mai, unde imaginile nu arătau nicio navă. Pozițiile false erau recepționate de o antenă din Novorossiisk. Poziția reală nu a fost găsită.
- ✅ **Metoda e cea a noastră:** detecțiile Sentinel-1 au fost corelate automat cu AIS. *„All four of the tankers were found to be missing from S1 imagery after entering the Black Sea, often repeatedly over several weeks.”* TIVY GOLD *„was not detected in eleven S1 scenes”* în perioadele cu poziții false, dar a fost detectată normal înainte, după și între ele.
  - Corespunde semnalului `ais_no_radar_return` din `xref.py`: navă mare cu AIS în larg, fără ecou radar la poziția raportată.
- ⚠️ Sentinel-1 a dovedit **absența** de la poziția transmisă. Poziția reală a venit din imagini optice Planet / SkySat, nu din Sentinel-1.
- ⚠️ Autorul nu afirmă motivul: *„We can't be sure of the motivation the operators of these four vessels had for falsifying their data.”* În pitch spunem „poziții falsificate, dovedite prin radar”, nu „contrabandă”.
- ❓ Articolul nu dă numere IMO sau MMSI. Nu le adăugăm din alte surse fără verificare.

### Amploarea: ~16.000 de goluri AIS în Marea Neagră (date GFW)
Sursa: Follow the Money, D. Tokmetzis, J. Pinster, B. Schohaus, *„Russia's dark fleet goes darker as fears grow over arms smuggling and sanctions evasion”*, 9 decembrie 2025, parțial paywall ([FTM](https://www.ftm.eu/articles/switching-ais-off-shadow-fleet-going-even-darker)).

- ✅ Date: poziții AIS de la **Global Fishing Watch**, septembrie 2020 – septembrie 2025, pentru **1.378 de nave** legate de Rusia, comparate cu nave din Olanda, Germania, Belgia și Norvegia.
- ✅ *„Most gaps – roughly 16,000 – occurred in the Black Sea.”*
- ✅ În primele opt luni din 2025 au fost de peste două ori mai multe goluri AIS notabile decât în primul an de război. Navele legate de Rusia au avut de peste șase ori mai multe goluri decât grupul de comparație. Opt dintre navele analizate au fost implicate în transporturi de arme.
- ✅ Citat (Niels Woudstra, fost ofițer de marină olandez): *„If a ship deliberately turns off its AIS, you can assume that it has something to hide.”*
- ⚠️ Analiza e jurnalistică, făcută pe date GFW, nu un studiu peer-reviewed. ❓ Pragul cu care FTM definește un gol „notabil” nu l-am văzut, pentru că o parte din articol e în spatele paywall-ului.
- ⚠️ Un gol AIS nu dovedește singur o ilegalitate: poate fi defecțiune, acoperire slabă sau motive de siguranță ([Kronsteyn Law](https://www.kronsteyn.law/en/ais-switch-offs-eu-shadow-fleet-sanctions)). De aici argumentul pentru radar: confirmă fizic ce s-a întâmplat în gol.

### Context suplimentar (nu e GFW)
- ✅ Bellingcat, 21 aug 2023: cel puțin 10 nave identificate care au încărcat cereale la Sevastopol pe ascuns. Peste 6.000 de transferuri ship-to-ship în strâmtoarea Kerci de la invazie, după analiza Bellingcat și a partenerilor (Scripps News, Lloyd's List). Folosește în principal imagini optice Planet ([Bellingcat 2023](https://www.bellingcat.com/news/2023/08/21/russias-ghost-ships-and-the-evolution-of-a-grain-smuggling-operation/)).
- ✅ Bellingcat, 23 oct 2025: Irtysh (IMO 9664976), Matros Pozynich (IMO 9573816) și Zafar (IMO 9720263) aveau AIS-ul oprit la încărcarea în Sevastopol. Irtysh a avut un gol AIS de două săptămâni pe drumul spre Yemen ([Bellingcat 2025](https://www.bellingcat.com/news/2025/10/23/russias-grain-smuggling-fleet-continues-undeterred/)). Imagini Vantor (fost Maxar) și Planet, fără SAR.
  - ⚠️ Acestea sunt IMO-uri **reale**. Nu le folosim în demo cu anomalii inventate (regula din `AGENTS.md`). Le cităm doar cu ce scrie Bellingcat.
- ⚠️ Windward, 4 nov 2026 (**cifre de vânzător**): șapte tancuri sancționate transmiteau că sunt în derivă lângă intrarea în Bosfor, timp de ~2–3 săptămâni, în timp ce mergeau la Novorossiisk. Au fost găsite cu imagini satelitare. Navele nu sunt numite ([Windward](https://windward.ai/blog/seven-shadow-fleet-tankers-spoof-ais-to-hide-novorossiysk-voyages/)).

## Interferență GNSS și spoofing în Marea Neagră

- ✅ Spire: până în primăvara lui 2025, semnalele GNSS falsificate deasupra Mării Negre ajunseseră aproape zilnice. Printre navele comerciale cele mai afectate erau cele **de la est de Constanța** și de la sud de Insula Șerpilor ([Spire](https://spire.com/blog/space-reconnaissance/gnss-interference-report-black-sea-romanian-airspace/)).
- ✅ Skuld, februarie 2026: nave care raportează poziții false și afișaje AIS haotice în nordul Mării Negre ([Skuld](https://www.skuld.com/topics/port/port-news/europe/maritime-security-in-the-northern-black-sea-operational-realities-and-emerging-risks/)).
- ✅ Preprint academic (SeaSpoofFinder, ianuarie 2026): tipare recurente de spoofing în Marea Baltică, **Marea Neagră**, Murmansk și alte zone. Autorii avertizează că AIS-ul singur nu permite o atribuire definitivă ([arXiv 2602.16257](https://arxiv.org/html/2602.16257v1)).
  - Asta e exact argumentul pentru radar: **o sursă independentă de GNSS-ul navei**.
- ⚠️ Windward: Marea Neagră ar reprezenta 30% din navele afectate de bruiaj GPS în T3 2026. **Sunt cifre ale unui vânzător**, nu o verificare independentă ([Windward](https://windward.ai/?p=59024)).
- ⚠️ Atribuirea către Rusia apare la Spire și Bursa.ro, dar e contestată. Nu o afirmăm în pitch.

## Nave „întunecate”: amploarea, la nivel global

- ✅ Nature, ianuarie 2024 (Paolo, Kroodsma et al., Global Fishing Watch): pe 5 ani de imagini radar Sentinel-1 (2017–2021), comparate cu AIS, **~75% din navele de pescuit industrial nu erau urmărite public**. Pentru navele de transport și energie, procentul e mai mic ([ESA](https://www.esa.int/Applications/Observing_the_Earth/Copernicus/Sentinel-1/Sentinel-1_and_AI_reveal_75_of_fishing_vessels_not_tracked), [Yale e360](https://e360.yale.edu/digest/dark-fishing-vessels-asia)).
  - E **exact aceeași metodă ca a noastră** (Sentinel-1 + AIS), la scară globală, publicată în Nature. Cel mai puternic argument științific că abordarea funcționează.
  - ⚠️ Același studiu spune că o parte din navele „netrackuite” se datorează acoperirii slabe, nu opririi intenționate.
- ✅ Cifrele exacte din rezumatul studiului ([Paolo et al. 2024, Nature](https://consensus.app/papers/details/w:4bbdd621-a83a-4aba-a570-7c945f8292f3/?utm_source=claude_code)): **72–76%** din navele de pescuit industrial nu sunt urmărite public, iar **21–30% din activitatea navelor de transport și energie** lipsește din sistemele publice de urmărire.
- ⚠️ Am citit doar rezumatul și descrierea setului de date, nu textul integral. Pagina nature.com a cerut autentificare. DOI-ul `10.1038/s41586-023-06825-8` redirecționează spre login, deci n-am confirmat conținutul pe el. Citați studiul prin titlu și autori.

## Cine mai face asta (concurență)

| Cine | Ce | Acces |
|---|---|---|
| **EMSA, Copernicus Maritime Surveillance** | detecție de nave din SAR + corelare AIS, livrare în ~30 de minute ([EMSA](https://emsa.europa.eu/csn-menu.html)) | ✅ **acces restricționat** la utilizatori autorizați, activat la cerere. Adică autorități, nu firme private (B2G). **Gol de piață pentru B2B** |
| Windward, Kpler, Spire, Lloyd's List Intelligence | analiză de risc maritim, nave întunecate, STS | comerciale. Preț de listă public doar la Windward; restul cer „contact sales” (vezi [Prețuri publice](#prețuri-publice-ale-concurenței-căutare-din-2026-11-29)) |
| TankerTrackers | urmărire de tancuri cu imagini satelitare și fotografii de la mal; hartă „dark fleet”, alerte de manipulare AIS | comercial, **prețuri publice** (vezi mai jos). Doar tancuri |
| Ursa Space | detecție de nave întunecate din SAR, corelată cu AIS; monitorizare la comandă ([Ursa Space](https://ursaspace.com/node/1061)) | comercial, fără preț public (pagină citită pe 2026-11-29) |
| Dryad Global | screening de sancțiuni pe nave, vândut pe trepte de 50 / 500 / nelimitat verificări pe lună ([Dryad Global](https://www.dryadglobal.com/sanctions-screening)) | comercial, fără preț public (pagină citită pe 2026-11-29). Singurul exemplu citit de **ambalare** a verificării pe navă |
| RightShip | vetting de nave și scor de siguranță pentru navlositori ([RightShip](https://rightship.com/solutions/shipowner/vessel-health-check)) | comercial, fără preț public (pagină citită pe 2026-11-29). Nu folosește radar, din ce scrie pe pagină |
| Skylight (Allen Institute for AI) | detecție de nave întunecate din Sentinel-1 ([Skylight](https://www.skylight.global/)) | gratuit, dar doar pentru guverne, organizații regionale și ONG-uri (pagină citită pe 2026-11-29) |
| Global Fishing Watch | detecții SAR + AIS, focus pe pescuit | gratuit, non-profit |
| KINEIS + LuxSpace | `Kintrust'63` estimează poziția navei din semnalul AIS însuși, nu din GNSS-ul navei, ca să detecteze spoofing ([AJOT](https://www.ajot.com/news/lloyds-list-intelligence-builds-ais-data-leadership-with-new-kineis-partnership)) | comercial. KINEIS e pe lista CASSINI |

- ⚠️ Văzute doar în rezumatul căutării, pagina necitită: Vantor Maritime Sentry (fuziune SAR + optic + AIS) și proiecte finanțate de ESA cu idei apropiate (NEPTUNE, EO-VTI, Vake / Windjammer). Niciunul cu preț public.
- ❓ Nu am găsit niciun startup regional (Marea Neagră sau estul Mediteranei) care face asta. Absența dintr-o căutare nu e dovadă că nu există.

## Prețuri publice ale concurenței (căutare din 2026-11-29)

Două treceri anterioare pe site-urile vânzătorilor nu găsiseră niciun preț. Pe 29 nov am căutat acolo unde prețurile scapă: marketplace-uri cloud, pagini de FAQ, achiziții publice. Monedele sunt cele de pe pagini; **nu am convertit nimic** (nu avem un curs cu sursă).

### Citite direct pe pagină (verificate în browser pe 2026-11-29)

- ✅ **Windward, „Trading and Shipping Maritime AI platform”: 29.000,00 $ pe 12 luni, pe „platform user”** ([AWS Marketplace](https://aws.amazon.com/marketplace/pp/prodview-poyecpezfq2ee)). ⚠️ E **preț de listă**; pagina spune că termenii se negociază prin „private offer”, deci prețul real plătit poate fi altul. Se citează mereu cu cele trei precizări: pe utilizator, preț de listă, ofertă privată.
- ✅ **Windward, „Government and Public Sector Maritime AI Platform”: 500.000,00 $ pe 12 luni** ([AWS Marketplace](https://aws.amazon.com/marketplace/pp/prodview-cwdul7vkstyoa)). Scară guvernamentală, nu e comparabil cu clientul nostru.
- ✅ **TankerTrackers** ([FAQ](https://tankertrackers.com/faq/entry/what-products-and-services-are-available)):
  - **Corporate Lite: 12.000 $ pe an**, 3 licențe. Nu arată identitatea navelor în rapoarte și nu are căutare pe navă.
  - **Corporate: 50.000 $ pe an sau 5.000 $ pe lună**, 10 licențe. Are pagini pe navă, harta „dark fleet”, alerte de manipulare AIS. Pagina spune că e gândit pentru clienți guvernamentali și de tip P&I.
  - ⚠️ Doar tancuri. Pagina spune „satellite imagery”, fără să precizeze tipul; că ar fi optice (Planet) am văzut doar într-un rezumat de căutare.

### Văzute doar în rezumatul căutării (pagina nu s-a deschis)

- ⚠️ Reînnoiri de abonamente la instituții publice britanice: Lloyd's List Seasearcher 13.673,25 £ (ian 2021 – ian 2022); „Sea Searcher Premium” 36.785 £ cu TVA pe doi ani (sep 2025 – sep 2027); S&P Global 19.942,70 £ fără TVA (apr 2025, produsul nu e numit). Site-urile de achiziții au răspuns cu 403, deci cifrele **nu sunt verificate pe pagină**.
- ⚠️ Windward, raport anual 2023: ACV 34,5 mil. $ la ~200 de clienți, din care 10,5 mil. $ de la 156 de clienți comerciali. 🧮 10,5 mil. / 156 ≈ 67.000 $ pe client comercial. PDF-ul nu s-a deschis; cifra **nu intră în pitch** până nu îl citim.
- ⚠️ Afirmația „20.000–80.000 $ pe an” pentru Windward / Pole Star apare doar într-o listare care a dat 404. Nu o folosim. La fel, „75.000 $+ pe an” și „de 10 ori mai ieftin” rămân retrase.

### Fără preț public (pagini citite, „contact sales”)

Pole Star PurpleTRAC și On Demand, Lloyd's List Seasearcher, S&P Maritime Intelligence Risk Suite, Kpler și MarineTraffic Enterprise, Spire Maritime, ICEYE, KSAT, OceanMind.

### Ce NU sunt comparabile

Urmărirea de nave pentru consumatori (de exemplu VesselFinder Satellite, 119 € pe lună, „individual use”, [pagina de prețuri](https://www.vesselfinder.com/get-premium)) și screeningul de entități (ComplyAdvantage, OpenSanctions) au prețuri publice mici, dar nu sunt verificări de comportament al navei. Nu le prezentăm ca preț al unui concurent.

### Ce lipsește

- ❓ **Niciun preț public pe raport de navă**, la niciun vânzător.
- ❓ **Podeaua de cost e necunoscută**: nu avem ofertă pentru AIS satelitar cu drept de revânzare. VesselFinder vinde credite API (5.000 de credite la 175 EUR, [pagina API](https://www.vesselfinder.com/vessel-positions-api), verificat în browser pe 2026-11-29), dar nu am găsit pe pagină nimic despre revânzare sau produse derivate. Datele GFW sunt doar pentru uz necomercial ([09](09-idei-din-todo.md)).
- ❓ Nu am ajuns la: prețurile planurilor MarineTraffic (în spatele unui comutator), Starboard (pagina de prețuri a dat 404 la a doua citire), Geollect, Kayrros, Sayari, MyShipTracking (403).

## Cine ar plăti (B2B)

❓ **Asta e cea mai mare gaură de piață.** TODO-ul cere „min. 5 interviuri / scrisori de intenție” și nu am încă nicio sursă despre:
- cât plătesc băncile, asigurătorii sau traderii pentru due diligence pe nave;
- dacă un client ar accepta un produs cu revizită de câteva zile, nu în timp real.

Ce putem spune cu sursă: sancțiunile se aplică pe nave anume (listă publică, 670+), iar cei care asigură, finanțează sau încarcă o navă sancționată au o expunere legală. ✅ Documentat în circularele P&I ([Gard](https://www.gard.no/en/circulars/07-2026-eu-sanctions-21st-sanctions-package-against-russia/), [Skuld](https://www.skuld.com/topics/legal/sanctions/russia/eu-sanctions-21st-sanctions-package-against-russia/)).

- ⚠️ Singura cifră de buget găsită (căutare din 2026-11-29): un raport sponsorizat de Marcura dă 1.500–3.500 (moneda nu e precizată în articol) cost de onboarding și KYC **pe contrapartidă** ([MarineLink](https://www.marinelink.com/news/rising-sanctions-compliance-complexity-536506)). E costul unui proces intern, nu prețul unui produs, și e pe contrapartidă, nu pe navă.

## Prețul din pitch (2026-11-29)

Sursa: slide-ul „Business Model & Unit Economics” din deck-ul de pitch, trimis de Andrei pe 2026-11-29. Același preț e afișat pe site, în secțiunea „Pricing” din `public/index.html`.

- **Preț: 1.000 € pe lună pe client**, B2B SaaS pentru bănci, asigurători și porturi. 🧮 12 × 1.000 € = 12.000 € pe an.
- **Lunile 1–3: piloți gratuiți.** Din luna 4: vânzare directă B2B.
- **Costuri lunare din slide: ~1.000 €**, din care sub 200 € servere CPU (date Sentinel-1 gratuite, fără GPU) și ~800 € flux comercial de AIS istoric.
  - ❓ Nu am văzut nicio ofertă de la un furnizor de AIS pentru cei ~800 € și nicio măsurătoare pentru cei sub 200 €. Până apare o sursă, sunt estimări ale echipei. Contează și dacă oferta de AIS permite revânzarea sau produse derivate (vezi „Ce lipsește” mai sus).
- **Prag din slide:** 1 client acoperă infrastructura. 🧮 1.000 € venit față de ~1.000 € cost pe lună, deci fără marjă la primul client. „5 clienți = salariile echipei” ❓ depinde de o cifră de salarii pe care nu o avem scrisă nicăieri.
- ⚠️ **De corectat în slide:** scrie „Enterprise competitors: Windward, Kpler, €30,000+ / year”. Ce am putut verifica e **29.000 $ pe 12 luni pe utilizator, preț de listă**, la Windward (în dolari, nu euro; vezi „Prețuri publice” mai sus). Pentru **Kpler nu există niciun preț public**. Formulare susținută de sursă: „Windward: 29.000 $ pe utilizator pe an (preț de listă, AWS Marketplace)”. Site-ul folosește deja cifrele verificate.
- ⚠️ La 12.000 € pe an, prețul nostru e egal ca cifră cu TankerTrackers Corporate Lite (12.000 $ pe an), care însă nu arată identitatea navelor. Comparația de pe site e cu planurile la nivel de navă (29.000 $ pe utilizator, 50.000 $), în monede diferite, **fără multiplu**.
- ❓ Prețul nu e validat cu niciun client ([intrebari-deschise.md](intrebari-deschise.md), întrebarea 13).
- ⚠️ Scorul învățat pe date GFW nu poate face parte dintr-un produs plătit cât timp întrebarea despre termeni e deschisă ([intrebari-deschise.md](intrebari-deschise.md), 34 și 36).

## Variantă anterioară de preț (propunere din 2026-11-29, neadoptată)

❓ Propunere făcută înainte ca echipa să aleagă prețul din pitch. Rămâne aici ca alternativă de testat în interviuri, nu ca preț al produsului. Modelul de plată e încă marcat 💬 în `TODO.md`.

- **Model propus:** abonament anual, cu preț după numărul de nave urmărite, plus raport unic plătit ca ușă de intrare. Nu pe utilizator.
  - De ce abonament: o singură trecere Sentinel-1 e o fotografie; o navă urmărită adună dovezi trecere după trecere. Costurile (procesarea fiecărei treceri, fluxul AIS) sunt fixe, deci au nevoie de venit recurent.
  - De ce pe navă și nu pe utilizator: echipele de conformitate ale firmelor regionale au 1–3 oameni (❓ presupunere, de verificat în interviuri), iar valoarea crește cu flota. ✅ Windward taxează pe „platform user”, iar planurile TankerTrackers au preț fix cu un număr limitat de licențe incluse, 3 sau 10 (sursele de mai sus), deci „utilizatori nelimitați” e o diferență vizibilă.
  - De ce și raport unic: traderul care verifică o navă înainte de un charter nu semnează un contract anual ca să încerce.
- **Cifre propuse:** **4.900 € pe an pe companie**, până la 50 de nave urmărite în Marea Neagră, utilizatori nelimitați; **99 € pe raport unic**.
  - 🧮 4.900 € / 50 de nave = 98 € pe navă pe an. Raportul unic (99 €) costă cât o navă urmărită un an întreg, deci cine verifică des trece pe abonament: 50 de rapoarte unice = 4.950 €.
  - ⚠️ Abonamentul e sub prețurile citite pentru unelte la nivel de navă (29.000 $ pe utilizator la Windward, 50.000 $ la TankerTrackers Corporate), dar comparația e între monede și produse diferite. **Nu afirmăm un multiplu** („de N ori mai ieftin”).
  - ❓ Pentru raportul unic nu există niciun comparabil.
- **Riscuri:**
  - ❓ Fără oferta de AIS satelitar nu știm dacă prețul acoperă costul. Nu promitem o marjă.
  - ⚠️ Scorul învățat pe date GFW nu poate face parte dintr-un produs plătit cât timp întrebarea despre termeni e deschisă ([intrebari-deschise.md](intrebari-deschise.md), 34 și 36). Prețul acoperă verificarea radar–AIS și dosarul.
  - ❓ Un preț prea mic poate citi „jucărie” la un cumpărător de conformitate. De testat în interviuri.
- **Întrebarea care confirmă sau infirmă modelul:** „Verificați aceleași nave în mod repetat sau de fiecare dată altă navă?”

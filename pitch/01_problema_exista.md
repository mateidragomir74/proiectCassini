# 1. Problema există: nave care mint despre poziția lor în Marea Neagră

Toate cifrele și citatele de mai jos vin din sursele publice indicate, verificate pe 2026-11-28.
Nu adăugați cifre care nu apar în sursă. Dacă un juriu deschide link-ul, trebuie să găsească exact ce am spus.

---

## Piatra de fundație: 4 tancuri, poziții false, absente pe radarul Sentinel-1

**Sursa:** Bjorn Bergman (SkyTruth / Global Fishing Watch), *„Tankers Falsify AIS Tracking Positions to
Hide Entry into Russian Black Sea Ports”*, publicat de SkyTruth pe 31 mai 2023, republicat de Global Fishing Watch.
<https://globalfishingwatch.org/article/tankers-falsify-ais-tracking-positions-to-hide-entry-into-russian-black-sea-ports/>

**Ce s-a întâmplat (ianuarie–mai 2023):** patru tancuri au intrat în Marea Neagră prin Bosfor și au transmis
AIS piste false în vestul Mării Negre, lângă coasta Bulgariei și a României. În realitate erau la porturile
rusești Taman / strâmtoarea Kerci, la aproximativ 400 de mile distanță.

| Navă | Lungime, pavilion | Poziție transmisă (falsă) | Unde era de fapt |
|---|---|---|---|
| GINZA | 176 m, Liberia | peste 12.000 de poziții AIS false, 18 ian – 5 mar 2023 | la cheiul din Taman, 9–11 feb (imagini Planet) |
| TIVY GOLD | 176 m, Liberia | lângă Burgas, Bulgaria, 18 feb – 6 apr 2023 | Taman, dana 5 a terminalului de cereale, 25–27 mar |
| KATSUYAMA | 186 m, Insulele Marshall | lângă coasta bulgară, 5 mar – 10 apr 2023 | Taman, dana 5, până pe 15 apr; a livrat apoi 34.500 t de ulei de floarea-soarelui la Kandla, India |
| LOURA B (fost VIVIANA) | 183 m, Barbados | „ancorată” la ~40 mile de România, 25 apr – 6 mai 2023, unde imaginile nu arătau nicio navă | poziția reală nu a fost găsită; pozițiile false erau recepționate de o antenă din Novorossiisk |

**Cum au fost prinse:** detecțiile automate Sentinel-1 au fost comparate cu AIS-ul.
- *„All four of the tankers were found to be missing from S1 imagery after entering the Black Sea, often
  repeatedly over several weeks.”*
- TIVY GOLD *„was not detected in eleven S1 scenes”* în perioada cu poziții false, deși era *„detected
  normally before, after, and between these date ranges.”*
- Pozițiile reale au fost confirmate apoi cu imagini optice Planet / SkySat.

**De ce e piatra noastră de fundație:** e exact semnalul `ais_no_radar_return` din ShadowAudit. O navă de
peste 80 m raportează o poziție în larg, iar Sentinel-1 arată apă goală acolo. SkyTruth a făcut-o ca analiză
punctuală, de mână. ShadowAudit o face automat, la fiecare trecere, pentru toate navele mari din bazin, și
leagă rezultatul de numărul IMO.

**Atenție la formulare:** autorul scrie *„We can't be sure of the motivation the operators of these four
vessels had for falsifying their data.”* Spunem „poziții falsificate, dovedite prin radar”, nu „contrabandă
dovedită”. Articolul nu dă numere IMO, deci nu le inventăm.

---

## Amploarea: ~16.000 de goluri AIS în Marea Neagră (pe date Global Fishing Watch)

**Sursa:** Follow the Money, Dimitri Tokmetzis, Jesse Pinster, Birte Schohaus, *„Russia's dark fleet goes
darker as fears grow over arms smuggling and sanctions evasion”*, 9 decembrie 2025 (parțial paywall).
<https://www.ftm.eu/articles/switching-ais-off-shadow-fleet-going-even-darker>

- Datele: poziții AIS de la **Global Fishing Watch**, septembrie 2020 – septembrie 2025, pentru 1.378 de nave
  legate de Rusia, comparate cu nave din Olanda, Germania, Belgia și Norvegia.
- *„Most gaps – roughly 16,000 – occurred in the Black Sea.”*
- În primele opt luni din 2025 au fost de peste două ori mai multe goluri AIS notabile decât în primul an de război.
- Navele legate de Rusia au avut de peste șase ori mai multe goluri AIS decât grupul de comparație.
- Opt dintre navele analizate au fost implicate în transporturi de arme.
- Citat bun pentru pitch (Niels Woudstra, fost ofițer de marină olandez): *„If a ship deliberately turns off
  its AIS, you can assume that it has something to hide.”*

---

## Context suplimentar (nu e Global Fishing Watch, folosiți doar dacă e nevoie)

Ați zis să ne limităm la Global Fishing Watch, deci cele două de mai sus sunt baza. Acestea doar arată că
fenomenul continuă și azi:

- **Windward**, Michelle Wiese Bockmann, *„Seven Shadow Fleet Tankers Spoof AIS to Hide Novorossiysk
  Voyages”*, 4 nov 2026. Șapte tancuri sancționate transmiteau că sunt în derivă lângă intrarea în Bosfor,
  timp de 2–3 săptămâni, în timp ce mergeau la Novorossiisk. Windward le-a găsit cu imagini satelitare.
  Articolul nu numește navele. <https://windward.ai/blog/seven-shadow-fleet-tankers-spoof-ais-to-hide-novorossiysk-voyages/>
- **Bellingcat**, *„Russia's Ghost Ships and the Evolution of a Grain Smuggling Operation”*, 21 aug 2023.
  Cel puțin 10 nave identificate care au încărcat cereale la Sevastopol cu AIS-ul oprit; peste 6.000 de
  transferuri ship-to-ship în strâmtoarea Kerci de la invazie. Folosește în principal imagini optice Planet.
  <https://www.bellingcat.com/news/2023/08/21/russias-ghost-ships-and-the-evolution-of-a-grain-smuggling-operation/>
- **Bellingcat**, *„Russia's Grain Smuggling Fleet Continues Undeterred”*, 23 oct 2025. Irtysh (IMO 9664976),
  Matros Pozynich (IMO 9573816) și Zafar (IMO 9720263), cu AIS oprit la încărcare în Sevastopol.
  <https://www.bellingcat.com/news/2025/10/23/russias-grain-smuggling-fleet-continues-undeterred/>

---

## Cum o spunem în pitch (30 de secunde)

> În 2023, patru tancuri de peste 175 m au transmis săptămâni întregi că stau lângă coasta Bulgariei și a
> României. Radarul Sentinel-1 a arătat apă goală acolo, scenă după scenă. Erau de fapt la 400 de mile, în
> porturi rusești. Global Fishing Watch și SkyTruth au găsit asta de mână. Iar pe datele GFW, Marea Neagră
> are aproximativ 16.000 de goluri AIS la navele legate de Rusia. Băncile și asigurătorii verifică azi doar
> AIS-ul. ShadowAudit face verificarea cu radarul automat, pentru fiecare navă, înainte să plătească cineva.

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

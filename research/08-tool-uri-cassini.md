# 08: Tool-urile CASSINI: ce folosim și ce nu

Lista e luată de pe pagina oficială de tool-uri a hackathonului: https://www.cassini.eu/hackathons/node/104.
Tema ediției: *EU Space for Peace and Resilience*.

## Pe ce challenge stă proiectul

| Challenge | Potrivire |
|---|---|
| 3. Countering transnational crime and terrorism with space data: monitorizarea granițelor și a infrastructurii critice, detecția rutelor și a tiparelor de contrabandă | ✅ **principal**: nave întunecate, AIS oprit, transferuri STS |
| 1. Cybersecurity for space-based strategic enablers: validarea semnalelor, anomalii detectate cu observarea Pământului | ✅ secundar: „no radar return” = poziție AIS sau GNSS posibil falsă. Zonele de bruiaj GNSS din TODO și verificarea OSNMA intră tot aici |

## Tool-uri folosite acum

| Tool | Ce folosim | E pe lista CASSINI? |
|---|---|---|
| Copernicus Sentinel-1 (datele) | imaginile radar | ✅ (Copernicus) |
| Microsoft Planetary Computer | căutare și descărcare Sentinel-1 | ❌ |
| aisstream.io | AIS live | ❌ |
| OpenStreetMap / Overpass | linia de coastă | ❌ |
| Galileo | nimic încă (README: `[TBA]`) | – |

## Tool-uri de pe listă pe care **nu** le folosim (încă)

| Tool CASSINI | Ce ne-ar da | Efort estimat | Stare |
|---|---|---|---|
| **Copernicus Data Space Ecosystem (CDSE)** | aceleași scene Sentinel-1 GRD, direct din sursa oficială. Include Sentinel-1D din 17 aprilie 2026 ([CDSE](https://dataspace.copernicus.eu/node/3210)). Oferă STAC, openEO, Sentinel Hub, JupyterLab, plus putere de calcul pe durata hackathonului | mic: `catalog.py` e deja pe STAC, se schimbă endpoint-ul și autentificarea | ❓ neîncercat. Cotele gratuite (Sentinel Hub ~10.000 PU/lună, credite openEO) au cifre diferite în surse diferite ([CDSE Quotas](https://documentation.dataspace.copernicus.eu/Quotas.html), [CDSE openEO credits](https://documentation.dataspace.copernicus.eu/APIs/openEO/credit_usage.html)) |
| **KINEIS** | AIS **satelitar** (constelație de 25 de nanosateliți), deci și nave în larg, departe de receptorii terestri ([LSEG](https://www.lseg.com/en/data-analytics/products/workspace/updates/lseg-launches-vessel-tracking-solution)). Partenerii lor au și un produs care estimează poziția din semnal, nu din GNSS-ul navei, util la spoofing ([AJOT](https://www.ajot.com/news/lloyds-list-intelligence-builds-ais-data-leadership-with-new-kineis-partnership)) | necunoscut | ❓ Pagina KINEIS nu are API public sau free tier. Pagina CASSINI spune doar că participanții se pot „conecta la sateliți ca să testeze cu date live de la senzori”. **Trebuie întrebat mentorul sau organizatorul dacă au acces la S-AIS pentru hackathon** |
| **Galileo OSNMA** | autentificarea semnalului Galileo: dovada că o poziție GNSS nu e falsificată. Declarat operațional pe 24 iulie 2025 ([EUSPA](https://www.euspa.europa.eu/newsroom-events/news/testing-operations-galileo-osnma-service-now-available-users)) | mediu | ❓ În TODO apare „verificator de loguri OSNMA”, dar demo-ul nu e decis. Vezi [09](09-idei-din-todo.md) |
| **FlyPix AI** | detecție de obiecte în imagini satelitare, cu API și SDK Python (după pagina CASSINI) | necunoscut | ❓ nu știm dacă merge pe SAR |
| **APEx Algorithm Catalogue** | algoritmi gata făcuți pe CDSE | necunoscut | ❓ n-am verificat dacă are detecție de nave |
| Documente Galileo/EGNOS (GSC) | specificațiile OSNMA (Service Definition Document) | – | utile pentru verificatorul OSNMA |

## De ce contează

❓ Nu știu dacă juriul punctează explicit folosirea tool-urilor de pe listă. Criteriile de jurizare nu le-am putut citi (PDF-ul Participant Playbook nu s-a putut parsa). Dar tema e „EU Space”, deci Copernicus + Galileo trebuie să fie vizibile.

**Mutarea cea mai ieftină:** să luăm Sentinel-1 de pe CDSE în loc de MPC. Aceleași date, iar în pitch putem spune „Copernicus Data Space Ecosystem”.

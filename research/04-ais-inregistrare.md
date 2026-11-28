# 04: Înregistrarea AIS (`ais/recorder.py`, `ais/store.py`)

## Ce face codul

- Se conectează prin WebSocket la `wss://stream.aisstream.io/v0/stream` cu cheia din `AISSTREAM_API_KEY`. Se abonează la zona `aoi` și cere doar trei tipuri de mesaje: `PositionReport` (Clasa A), `StandardClassBPositionReport` (Clasa B) și `ShipStaticData`.
- Pozițiile se scriu în `data/ais/<area>/fixes-YYYYMMDD.csv` (t, mmsi, lat, lon, sog_kn, cog_deg), câte un fișier pe zi UTC. Datele statice (IMO, nume, tip, lungime) merg în `vessels.csv`.
- Viteza (SOG) ≥ 102,3 noduri și cursul (COG) ≥ 360° sunt salvate ca „necunoscut”.
- Lungimea navei e calculată ca `A + B`, adică distanțele de la antena GPS până la prova și până la pupa.
- Tipul navei vine din zecile codului AIS: 3x/5x special, 6x pasageri, 7x cargo, 8x tanc.
- La deconectare reîncearcă cu back-off exponențial între 5 s și 300 s. La fiecare 30 s scrie pe disc.
- ⚠️ Timestamp-ul `t` e **ora la care am primit mesajul**, nu ora din mesajul AIS.

## De ce funcționează (bazat pe standard)

### Valorile „necunoscut”
- ✅ În standardul AIS (ITU-R M.1371), viteza e în pași de 0,1 nod (0–102,2). Valoarea **1023 (= 102,3 noduri) înseamnă „not available”**. Cursul e în pași de 0,1° (0–359,9), iar **3600 (= 360,0°) înseamnă „not available”** ([USCG NAVCEN: Class A position report](https://www.navcen.uscg.gov/node/84), [ITU-R M.1371-6](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-6-202602-I%21%21PDF-E.pdf)). Codul tratează exact aceste valori.

### Cât de des raportează o navă
- ✅ O navă Clasa A ancorată sau acostată, care nu se mișcă mai repede de 3 noduri, raportează nominal **o dată la 3 minute** ([ITU-R M.1371-4, Tabelul 1](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-4-201004-S!!PDF-E.pdf)).
- ⚠️ Intervalele pentru navele în mers depind de viteză și de schimbările de curs, de la câteva secunde la câteva zeci de secunde. N-am extras tabelul exact din M.1371-6. Pentru noi contează un singur lucru: `max_interp_gap_min = 30` din `xref.py` e de câteva ori peste intervalul nominal, deci un gol de 30 de minute nu e normal la o navă Clasa A recepționată bine.

### Lungimea din A+B
- ✅ Mesajul static AIS conține dimensiunile A, B, C și D față de poziția antenei. A+B e lungimea navei ([ITU-R M.1371-6](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-6-202602-I%21%21PDF-E.pdf)). Datele statice sunt introduse de echipaj, deci pot fi greșite sau lipsă.

## Ce trebuie știut despre sursă (aisstream.io)

- ✅ Serviciul e gratuit, merge doar prin WebSocket, cu cheie API gratuită, și te abonezi pe zone dreptunghiulare ([aisstream.io](https://aisstream.io), [documentație](https://aisstream.io/documentation)).
- ✅ **E în beta: fără garanții de uptime, fără SLA, iar API-ul și modelele de obiecte „NU sunt stabile”** ([documentație aisstream.io](https://aisstream.io/documentation)).
- ❓ **Acoperire:** datele vin de la receptori terestri. N-am verificat câți receptori sunt pe coasta Varna și până unde în larg ajung. Se vede cel mai ușor din cifrele `status.json` după câteva ore de înregistrare: câte nave și câte poziții pe oră.
- ❓ **Termenii de utilizare (uz comercial, redistribuire) nu i-am citit.** Pentru un produs B2B trebuie citiți înainte de pitch, sau trebuie spus că în producție trecem pe AIS comercial sau satelitar.
- ✅ AIS-ul terestru raportează mai des decât cel satelitar. EMSA notează că, din cauza frecvenței mai mici a rapoartelor AIS satelitare, o detecție radar „uncorrelated” poate fi chiar lângă o navă AIS fără să fie aceeași ([EMSA FAQ](https://emsa.europa.eu/copernicus-faq/373-faq-cms-added-value/3642-the-system-reports-an-uncorrelated-vessel-but-when-the-ais-layer-is-superimposed-there-is-a-reporting-vessel-next-to-it-is-this-the-same-vessel.html)).

## Tool-uri

| Ce | Tool | Pe lista CASSINI? |
|---|---|---|
| AIS live | aisstream.io | ❌ Nu. Pe listă e **KINEIS** (constelație de 25 de nanosateliți cu AIS satelitar), vezi [08](08-tool-uri-cassini.md) |
| Bibliotecă | `websockets` | – |

# 05: AIS sintetic (`ais/synthetic.py`, `ais/imo.py`)

## Ce face codul

Pornește de la țintele radar **reale** ale unei treceri și inventează trafic AIS în jurul lor, cu seed fix (7):

| Ce plantează | Cum |
|---|---|
| Nave potrivite | cele mai multe ținte primesc o navă AIS. În port (< 15 km) stau ancorate și raportează la 180 s. În larg merg cu 8–13 noduri și raportează la 20 s. Poziția e decalată cu deplasarea în azimut pe care ar vedea-o radarul |
| Ținte întunecate | 3 ținte din larg (≥ 8 km de mal, în afara portului) nu primesc AIS |
| AIS oprit | un tanc merge spre una dintre țintele întunecate și își oprește AIS-ul cu 95 de minute înainte de trecere |
| Bărci mici | 3 pescadoare de 15–24 m raportează unde radarul nu vede nimic. E corect să lipsească: sunt prea mici, vezi [03](03-detectie-cfar.md) |
| Fără ecou | un cargo de 190 m raportează o poziție în larg unde radarul nu vede nimic (poziție posibil falsă) |

Zgomot realist: se pierd ~5% din mesaje, poziția are o abatere GPS de ~8 m (15 m la nava ancorată), iar viteza și cursul au și ele zgomot. Tot ce a fost plantat se scrie în `ground_truth.json`.

## De ce nu poate fi confundat cu trafic real

### Numele
`SYNTH ...`, plus `synthetic=1` în `vessels.csv`. Trivial, dar vizibil peste tot.

### MMSI-uri care încep cu 900
- ✅ Un MMSI are 9 cifre. La nave, primele trei sunt MID-ul (Maritime Identification Digits), care arată țara de pavilion ([ITU-R M.585-10](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.585-10-202604-I!!PDF-E.pdf)).
- ✅ Prefixele care încep cu 9 sunt folosite pentru dispozitive speciale: **970** AIS-SART, **972** man-overboard, **974** EPIRB-AIS ([USCG NAVCEN](https://cms-prod.navcen.uscg.gov/node/89), [UK MCA Safety Bulletin 30](https://www.gov.uk/government/publications/safety-bulletin-30-epirbs-coded-with-the-maritime-user-protocol-the-vessel-mmsi-must-start-with-a-valid-country-code-232-235/safety-bulletin-30-epirbs-coded-with-the-maritime-user-protocol-the-vessel-mmsi-must-start-with-a-valid-country-code-232-235)) și **98** pentru ambarcațiuni asociate unei nave-mamă (aceeași sursă UK).
- ⚠️ **N-am găsit în sursele citite o confirmare explicită că prefixul 900 nu e alocat nimănui.** Concluzia „nu există cod de țară 900” e corectă: niciun MID de navă nu începe cu 9. Dar familia 9xx e rezervată pentru alte utilizări. Ca să fim 100% siguri, trebuie verificată Anexa 1 din ITU-R M.585-10. ❓

### Numere IMO cu cifra de control greșită
- ✅ Un număr IMO are 7 cifre, ultima fiind cifra de control: ultima cifră a sumei 7·d1 + 6·d2 + 5·d3 + 4·d4 + 3·d5 + 2·d6 ([Wikipedia: IMO number](https://en.wikipedia.org/wiki/IMO_number)). `imo.py` implementează exact formula. `synthetic()` alege intenționat cifra de control + 1, așa că numărul **pică verificarea**. Niciun sistem care validează IMO nu-l poate lua drept o navă reală.
- 🧮 **Atenție: TODO-ul plănuiește un „scenariu demo pentru IMO 9412830 (simulat)”.** Am calculat: 9·7 + 4·6 + 1·5 + 2·4 + 8·3 + 3·2 = 130, ultima cifră e 0, iar ultima cifră a numărului e tot **0. Deci 9412830 e un IMO VALID** și poate aparține unei nave reale. Asta contrazice regula din `imo.py` (IMO-urile sintetice sunt invalide intenționat). `AGENTS.md` permite date reale despre nave, dar într-un scenariu *simulat* o anomalie atașată unui IMO real ar acuza public o navă reală de un comportament pe care nu l-a avut. ❓ Vezi [intrebari-deschise.md](intrebari-deschise.md).

## De ce e legitim să folosim AIS sintetic

- Scopul nu e să „dovedim” ceva cu el, ci să **testăm lanțul** cu un adevăr cunoscut: `ground_truth.json` spune exact ce trebuie găsit, deci putem măsura dacă `xref` îl găsește.
- Pentru pitch, regula din TODO e cea corectă: un badge vizibil `SIMULATED AIS` pe orice ecran care folosește date sintetice.
- ❓ **Încă nu există un test sau o cifră de tipul „pe N scenarii sintetice, xref găsește X% din țintele întunecate plantate”.** E ușor de generat (seed-uri diferite) și ar fi o cifră de validare onestă.

## Tool-uri

Niciun serviciu extern, doar `numpy` și `pyproj`. Imaginea radar de bază e reală (Sentinel-1).

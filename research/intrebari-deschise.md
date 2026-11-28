# Întrebări deschise (găurile)

Lucruri pe care nu le-am putut verifica din cod sau din surse publice. Fiecare are nevoie de un răspuns de la echipă sau de o verificare concretă. Ordinea e după cât de mult contează la pitch.

## Critice

1. **IMO 9412830 e un număr VALID.** 🧮 Cifra de control: 9·7 + 4·6 + 1·5 + 2·4 + 8·3 + 3·2 = 130, deci 0, și ultima cifră e 0. TODO-ul îl vrea pentru „scenariul demo (simulat)”. Dacă aparține unei nave reale, demo-ul *simulat* atribuie o anomalie inventată unei nave reale. Asta contrazice `imo.py` (IMO-urile sintetice sunt invalide intenționat). `AGENTS.md` permite date reale despre nave, dar nu anomalii inventate pe ele.
   → Îl schimbăm cu `imo.synthetic(n)` sau a fost ales intenționat? De unde vine?
2. **`ShadowAudit_README.md` nu e în repo.** TODO-ul trimite la el pentru ponderile scorului, API, Galileo și demo. Nu pot face research pe ce nu văd. Mi-l poți da?
3. **Imaginile vin de pe Microsoft Planetary Computer, nu de pe CDSE.** Datele sunt aceleași, dar CDSE e pe lista CASSINI și MPC nu. A fost o alegere conștientă (viteză, fără cont) sau putem trece pe CDSE?
4. **Nu există încă nicio cifră de validare cu AIS.** Pe 2026-11-28 am procesat local o trecere reală (Varna, 24 nov 2026): 15 ținte, dar fără AIS pentru ora aceea ([03](03-detectie-cfar.md)). Câte treceri ați procesat pe alte mașini și ce au dat (număr de ținte, rata de potrivire cu AIS)?
   → Cine pornește recorderul AIS la următoarea trecere? Estimări: **29 nov ~06:13** și **30 nov ~17:59**, ora României ([01](01-sentinel1-date.md)).
5. **Proveniența codului** (deja notată în TODO): README-ul spune că refolosim `EyeintheSky`, `AGENTS.md` spune „cod scris în timpul evenimentului”. Ce e adevărat? Regulamentul concursului poate avea reguli despre cod scris înainte de eveniment, iar eu nu l-am citit.

## Importante

6. **De ce doar polarizarea VV?** Literatura arată că VH sau VV+VH dau rezultate mai bune la navele mici ([03](03-detectie-cfar.md)). E o decizie de timp sau ați testat?
7. **Zona-tampon de lângă mal: 250 m (README) sau 400 m (cod)?**
8. **Valoarea `core_db = 8` dB:** pe ce scene a fost aleasă?
9. **aisstream.io:** ați citit termenii (uz comercial, redistribuire)? E în beta, fără SLA. Ce acoperire are la Varna (câte nave pe oră în `status.json`)?
10. **KINEIS:** organizatorii dau acces la AIS satelitar pentru hackathon? Pagina lor nu are API public.
11. **Prefixul MMSI 900:** am confirmat că familia 9xx e rezervată pentru dispozitive speciale (970, 972, 974, 98), dar nu că 900 e nealocat. Verificăm în ITU-R M.585-10, Anexa 1, sau trecem pe un prefix sigur?
12. **Galileo:** ce arătăm concret? Problema de fond e că AIS-ul nu transportă dovezi OSNMA ([09](09-idei-din-todo.md)). Cine ar furniza logul OSNMA în scenariul real?

## Piață

13. **Niciun interviu sau scrisoare de intenție încă** (TODO cere minimum 5). Nu am nicio sursă despre cât ar plăti un client B2B.
14. **Clientul țintă:** bancă (trade finance), asigurător P&I, trader sau port? Pitch-ul se schimbă în funcție de el.
15. **Revizita Sentinel-1:** răspuns măsurat, ~2,3 treceri pe săptămână peste Varna (10 scene în 30 de zile, la ~04:13 și ~15:59 UTC) ([01](01-sentinel1-date.md)). Rămâne întrebarea: e suficient pentru clientul ales?

## Din prima rulare reală (2026-11-28)

16. **T002 (+31 dB, lângă coasta Balcic / Kavarna): navă sau structură fixă?** Cine cunoaște zona sau poate verifica pe o imagine optică Sentinel-2 din aceeași zi?
17. **Poligonul de ancoraj Varna:** 8 din 15 ținte sunt în fața portului. Avem nevoie de o sursă oficială (autoritatea portuară bulgară sau hărțile hidrografice) pentru masca de ancoraje din TODO.
18. **Ce ramură rulăm pentru cifrele din pitch?** Rularea din 28 nov a folosit codul de pe `hackathon-build` (are `core_db = 8`), nu de pe `main`. Dacă `hackathon-build` intră în `main`, rezultatele rămân valabile. Altfel, rulăm din nou.

## Idee nouă de discutat: nave recomandate + motor de căutare ([09](09-idei-din-todo.md))

19. **O facem deloc?** Și dacă da, intră în pitch ca roadmap sau în demo?
20. **„Recomandat” vs. „fără indicatori de risc”:** ce formulare folosim, ca să nu ne asumăm răspunderea pentru o navă despre care nu știm tot?
21. **Plată per navă, abonament sau ambele?** Din ce interviuri scoatem răspunsul?
22. **De unde luăm tipul de marfă / capacitatea navei**, dincolo de categoria grosieră din AIS?

## AI: scor învățat din sancțiunile UE (ales pe 2026-11-28, [09](09-idei-din-todo.md))

23. **AIS istoric:** API-ul Global Fishing Watch dă evenimente istorice (goluri, staționări, porturi, întâlniri), gratuit, dar **doar pentru uz necomercial** ([09](09-idei-din-todo.md)). Rămân de hotărât:
    - Cine își face cont GFW și cu ce justificare? Formularul cere o organizație care „sprijină folosirea sustenabilă a resurselor oceanului”, iar GFW poate respinge contul.
    - Îi scriem lui GFW despre uz comercial sau prezentăm în pitch doar ca prototip de cercetare?
    - Flag-ul de gol intenționat cere ≥ 50 de mile marine de țărm, deci nu apare niciodată în zona Varna. Extindem zona de analiză spre larg?
    - Unde sunt clasificate tancurile (nu au tip separat) și dacă întâlnirile NON_FISHING-NON_FISHING prind transferurile tanc–tanc.
24. **Cine face lista navelor sancționate cu data listării** (IMO, pachet, dată), din anexele regulamentelor UE?
25. **Cine vorbește cu mentorul și când?** Întrebările sunt în [09](09-idei-din-todo.md), secțiunea „Întrebări pentru mentor”.
26. **Metoda pentru etichete incomplete și dezechilibru** (positive-unlabeled, metrică): de decis cu mentorul.

## De citit (n-am putut)

- Participant Playbook (PDF-ul nu s-a putut parsa): **criteriile de jurizare și cerințele de predare**.
- Rules of Contest: https://www.cassini.eu/hackathons/sites/default/files/2024-09/Rules%20of%20Contest%20-%20Cassini%20Hackathons%20Prize%20after%20Corrigendum%201.pdf
- Studiul din Nature 2024 (Paolo et al.): cifrele principale (72–76% pescuit, 21–30% transport și energie, detecție >90% la ≥50 m) sunt acum luate din rezumat și din descrierea setului de date. **Textul integral tot nu l-am citit** (nature.com cere autentificare).
- Articolul Follow the Money (9 dec 2025) e parțial în spatele paywall-ului: pragul pentru un gol AIS „notabil” nu l-am văzut.
- Metodologia Global Fishing Watch pentru „AIS gap events” (pragul exact).

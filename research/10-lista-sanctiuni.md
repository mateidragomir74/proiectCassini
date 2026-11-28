# 10: Lista UE a navelor sancționate (`risk/sanctions.py`, `data/sanctions/eu_vessels.csv`)

Situația la **24.7.2026**: ultima versiune consolidată a Regulamentului 833/2014, verificată pe 28.11.2026.

## Unde e lista

- ✅ Lista este **Anexa XLII** a Regulamentului (UE) nr. 833/2014 al Consiliului, cu titlul „List of vessels referred to in Article 3s” ([text consolidat 24.7.2026](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02014R0833-20260724)).
- ✅ Articolul 3s și Anexa XLII au fost introduse de pachetul 14, [Regulamentul (UE) 2024/1745](https://eur-lex.europa.eu/eli/reg/2024/1745/oj) („The following Annex is added…”).
- ✅ Fiecare rând din anexă are cinci coloane: număr, numele navei, numărul IMO, motivul includerii („Article 3s(2), point (b): …”) și „Date of application” (sursa: aceleași acte).
- ✅ Navele șterse din listă apar doar în text, de exemplu „entries 175, 176 and 177 are deleted” ([2025/1494, Anexa IX](https://eur-lex.europa.eu/eli/reg/2025/1494/oj)).

## Cum luăm datele și de ce nu direct din EUR-Lex

- ⚠️ Paginile EUR-Lex răspund scripturilor cu HTTP 202 și o provocare anti-bot (AWS WAF). Asta a observat un coleg pe 28.11.2026, nu o pagină oficială. Nici noi n-am putut citi nota legală EUR-Lex prin fetch automat.
- 🧮 Folosim depozitul CELLAR al Oficiului pentru Publicații, care servește aceleași documente: `GET http://publications.europa.eu/resource/celex/<CELEX>` cu `Accept: application/xhtml+xml`, `Accept-Language: eng`. Am verificat noi: răspunsul e HTTP 200, cu XHTML-ul actului (aceleași tabele ca în EUR-Lex).
- 🧮 Versiunile consolidate și actele care modifică 833/2014 le-am listat prin [endpoint-ul SPARQL](https://publications.europa.eu/webapi/rdf/sparql) (`--discover`). Pe 28.11.2026, cea mai nouă versiune consolidată era `02014R0833-20260724`.
- ✅ Ultimul act care modifică 833/2014 este [2026/2632](https://eur-lex.europa.eu/eli/reg/2026/2632/oj) (adoptat 25.11.2026, publicat în JO 26.11.2026 după antetul actului). Atinge Anexa IV, nu Anexa XLII. Codul verifică și 2024/2465, 2024/2761, 2026/124 și 2026/1805: niciunul nu atinge Anexa XLII.
- 🧮 Documentele stau în `cache/eurlex/` (în afara git-ului). Pentru construcția din 28.11.2026 au fost 4 interogări SPARQL, 8 versiuni consolidate și actul 2024/2761 descărcate, la cel puțin 1 s una de alta. Restul documentelor erau deja descărcate.

## Actele și numărătorile (🧮, ieșirea scriptului)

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

## Ștergeri și cazuri speciale

- ✅ Ștergeri: 2025/1494 șterge intrările 175, 176 și 177. 2025/2033 șterge intrările 14, 15, 260 și 329. 2026/506 șterge intrările 51, 72, 315, 437, 445, 448, 449, 504, 516, 532 și 553 (textele actelor de mai sus).
- 🧮 Cele 18 ștergeri de intrări înseamnă 17 nave scoase de tot. Intrarea 553 (AURA 1, IMO 9472634) era a doua intrare a aceleiași nave, care rămâne listată prin cealaltă intrare. Al 18-lea IMO scos este 7381556 (Ocean Jupiter, mai jos).
- ⚠️ **Ocean Jupiter.** 2025/1494 înlocuiește intrarea 304 cu același nume și aceeași dată de aplicare (21.5.2025), dar cu alt IMO: 7381556 devine 9308170. Actul nu explică de ce. Noi tratăm schimbarea ca o corectură. 9308170 primește listarea inițială (2025/932, 21.5.2025). 7381556 rămâne în fișier, marcat scos din listă de 2025/1494 la 20.7.2025. Atenție: numărul 9308170 a apărut public abia pe 19.7.2025. De aici vine diferența dintre „IMO noi” (106) și intrările adăugate (105) la pachetul 18. ❓ Nu am verificat cărei nave i-a aparținut 7381556.
- 🧮 Celelalte înlocuiri (intrările 66, 111, 112, 141, 283 și 284 în 2025/1494, intrarea 629 în 2026/1848) păstrează IMO-ul și data. Se schimbă numele (de exemplu „KRITI VIGOR” devine „STORMBRINGER (ex KRITI VIGOR)”) sau motivul.
- ✅ **Dubluri în textul oficial**: IMO 9333670 (MIKHAIL ULYANOV) apare la intrările 586 și 616. IMO 8862935 apare la intrările 633 și 686 ([text consolidat](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02014R0833-20260724)). În CSV fiecare IMO apare o singură dată, cu data primei intrări.
- ⚠️ Intrarea 217 (Hatti, 9247883) e scrisă în [2025/932](https://eur-lex.europa.eu/eli/reg/2025/932/oj) „Article 3s, paragraph 2(2), point (b)”, o formulare neobișnuită. Noi o citim ca punctul (b); e interpretarea noastră.
- 🧮 Scriptul nu a găsit nicio navă reintrodusă după ce fusese scoasă.
- 🧮 Numerele intrărilor sunt continue în fiecare act (de exemplu 343–447 în pachetul 18, 448–564 în 19, 565–605 în actul din decembrie 2025, 606–651 în 20, 652–692 în 21). Deci niciun rând nu a fost sărit la citire, nici cel cu un IMO scris greșit.

## Motivele includerii (🧮, pe cele 690 de IMO, după cel mai nou text în care apare nava)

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

## Ce dată folosim ca dată a listării

- 🧮 Alegerea noastră: `listed_on` este coloana „Date of application” din anexă, la prima intrare a navei.
- ✅ Actele verificate (2024/1745, 2025/1494, 2026/1848) intră în vigoare „on the day following that of its publication in the Official Journal”.
- 🧮 La toate intrările noi din toate cele nouă acte, data de aplicare este exact ziua de după publicare. Scriptul ar fi semnalat orice abatere și nu a semnalat niciuna. Singura excepție e IMO-ul corectat de la Ocean Jupiter (vezi mai sus).
- 🧮 Păstrăm separat `oj_date`, data publicării în Jurnalul Oficial, cu o zi mai devreme. Modelul trebuie să folosească doar comportamentul de **dinaintea lui `oj_date`**, pentru că din acea zi lista e publică.
- ❓ Data publicării nu e neapărat prima zi în care lumea a aflat. Pachetele sunt anunțate politic înainte de publicare și unele nave pot fi ținta presei sau a altor liste mai devreme. N-am măsurat acest efect.

## Limite

- ❓ **SUA (OFAC) și Marea Britanie (OFSI/FCDO)** au propriile liste de nave. Multe dintre aceste nave pot fi sancționate acolo mai devreme. Nu am verificat. Pentru model, o navă sancționată întâi de SUA poate avea comportament de „după sancțiune” înainte de data UE.
- ⚠️ `name` este numele din cel mai nou text oficial în care apare nava, iar `other_names` sunt alte forme văzute în actele anterioare. La momentul listării nava putea avea alt nume. Nu avem istoricul de nume din afara anexei.
- ⚠️ Lista e o etichetă de „sancționată de UE”, nu o dovadă de comportament ilegal la o anumită dată. Motivele (a)–(h) sunt foarte diferite. Doar punctul (b) vorbește direct de transport cu risc ridicat.
- ❓ Licența de reutilizare a textelor EUR-Lex: pagina [Commission legal notice](https://commission.europa.eu/legal-notice_en) spune că politica de reutilizare a Comisiei e pusă în aplicare prin Decizia din 12 decembrie 2011 (2011/833/UE). N-am putut citi nota legală EUR-Lex (blocată pentru scripturi), deci nu am confirmat că decizia acoperă textele publicate în Jurnalul Oficial.
- 🧮 Lista e valabilă la 24.7.2026. Un pachet nou adaugă nave noi. Pentru actualizare: `python -m shadowaudit.risk.sanctions --discover`, apoi actul nou se adaugă în `ACTS` și se rulează din nou scriptul.

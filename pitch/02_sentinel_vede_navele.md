# 2. Dovada că Sentinel-1 chiar vede navele

Surse publice, verificate pe 2026-11-28. Dovada noastră proprie, rulată pe o scenă reală peste Varna,
e în [03_dovada_noastra_varna.md](03_dovada_noastra_varna.md).

---

## Ce este Sentinel-1 (ESA / Copernicus)

Sursa: Copernicus SentiWiki, *Sentinel-1 Mission*. <https://sentiwiki.copernicus.eu/web/s1-mission>

- Radar în banda C. Funcționează **zi și noapte, prin nori**, pe orice vreme: *„SAR has the advantage of
  operating at wavelengths not impeded by cloud cover or lack of illumination.”*
- Modul IW (cel folosit de noi): fâșie de **250 km** lățime, rezoluție de 5 m × 20 m (single look).
- Revizitare: o orbită se repetă la 12 zile pentru un satelit, iar o pereche de sateliți dă o repetare
  exactă la 6 zile. Rutele maritime principale sunt acoperite în 1–3 zile.
- Sateliți: Sentinel-1A (lansat 3 apr 2014; sfârșitul operațiunilor era planificat pentru iunie 2026),
  Sentinel-1C (5 dec 2024), Sentinel-1D (4 nov 2025). Sentinel-1B s-a defectat în dec 2021.
- Datele sunt **gratuite și deschise**.

## Studiul de referință: Nature, 2024 (Global Fishing Watch)

[Paolo et al., *„Satellite mapping reveals extensive industrial activity at sea”*, Nature, 2024](https://consensus.app/papers/details/w:4bbdd621-a83a-4aba-a570-7c945f8292f3/?utm_source=claude_code)
Echipa Global Fishing Watch; primul autor, Fernando Paolo, lucrează la GFW. (Am citit rezumatul și descrierea
setului de date, nu textul integral; vezi [research/07](../research/07-problema-si-piata.md).)

Din rezumat și din descrierea setului de date ([date de antrenare](https://consensus.app/papers/details/w:a6e82195-f7a2-4251-8d39-4b9871670ef9/?utm_source=claude_code)):
- Au analizat **2 petabytes** de imagini Sentinel-1 și Sentinel-2 din 2017–2021, **67 de milioane** de
  fragmente de imagine, și le-au comparat cu **53 de miliarde** de poziții AIS.
- Detectarea obiectelor: peste 97% acuratețe. Estimarea lungimii navei: R² 0,84.
- **Rata de detecție: peste 70% pentru nave de 25 m și peste 90% pentru nave de 50 m sau mai mari.**
- **72–76% dintre navele industriale de pescuit** din lume nu sunt urmărite public, iar **21–30% din
  activitatea navelor de transport și energie** lipsește din sistemele publice de urmărire.

Pentru pitch: navele care ne interesează (tancuri, vrachiere, peste 80 m) sunt exact categoria pe care
Sentinel-1 o vede cel mai sigur.

## Validare independentă: Sentinel-1 + AIS

[Pelich et al., *„Large-Scale Automatic Vessel Monitoring Based on Dual-Polarization Sentinel-1 and AIS
Data”*, Remote Sensing, 2019](https://consensus.app/papers/details/w:fa388c07-8dc1-497d-9d32-9350288d17bc/?utm_source=claude_code)
- Testat în Canalul Mânecii și pe coasta Pacificului a Mexicului.
- **Rată de detecție de peste 80% pentru nave mai mari de 60 m**, mai mică pentru navele mici.
- Au găsit multe detecții radar fără AIS corespunzător, adică exact „navele întunecate”.

## Global Fishing Watch: proiectul Dark Vessels

<https://globalfishingwatch.org/research-project-dark-vessels/>
- *„Sentinel-1 uses Synthetic Aperture Radar (SAR) to image the earth's surface, allowing it to see through
  clouds and estimate vessel size as well as presence.”*
- Rezoluția *„lets us see the majority of vessels whose length is greater than 15 meters.”*
- GFW publică detecțiile radar deschis:
  <https://globalfishingwatch.org/data-download/datasets/public-sar-vessel-detections:v20231026>

## Limitele (spuneți-le singuri, înainte să le spună juriul)

- Pe radar nava e o pată luminoasă, nu o fotografie. Vezi că e acolo, cât e de lungă și cum e orientată.
  Nu vezi numele sau marfa. De aceea comparăm cu AIS.
- Bărcile mici (sub 20–25 m), din lemn sau fibră, se pot rata. Marea agitată dă ținte false.
- Satelitul nu filmează continuu, trece o dată la câteva zile. De aceea ShadowAudit face un audit pe
  30–180 de zile, nu urmărire live.

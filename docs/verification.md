# Verificare TOWER FARM — 7 decembrie 2026

- CUIScan: CUI 37723473, TOWER FARM TRANSYLVANIA SRL, activă.
- Company core: firma există, fără scraperFile sau lastScraped la verificarea inițială.
- Căutare peviitor după numele legal: HTTP 404, `No jobs found`.
- Organizația peviitor-scrapers: 184 de repository-uri verificate; fără corespondent după nume/CUI. Căutarea publică GitHub după nume/CUI nu a găsit un scraper.
- ANOFM: oferta 3464821, ÎNGRIJITOR ANIMALE, Porumbacu de Jos, Sibiu; un post, creată 2026-12-07, expiră 2027-01-20. Pagina canonică răspunde HTTP 200.

Testele și dry-run-ul verifică pregătirea locală. Rapoartele generate sunt în `docs/test-results/`; acestea sunt teste offline, nu dovezi de publicare reală.

## Rezultate locale

- 59 de teste offline reușite; includ republicarea după dispariția din index, deduplicarea la reluare, întârzierea indexării, erorile de căutare, minimizarea datelor și limitele curățării.
- Dry-run real: `valid=1`, `already_in_peviitor=0`, `planned_uploads=1`, `uploaded_this_run=0`, fără erori.
- Oferta pregătită: ÎNGRIJITOR ANIMALE, Porumbacu de Jos, `on-site`, URL ANOFM 3464821, expirare 2027-01-20.
- Validarea firmei a folosit CUIScan; verificările separate de recuperare și curățare au rulat doar în dry-run.
- Export Pages generat din datele filtrate; verificarea șablonului nu a semnalat schimbări ale subfolderului Python.

## Capitolul 13 — verificări după prima publicare

1. Confirmă că numărul acceptat de API corespunde numărului trimis.
2. Verifică URL-ul, CUI-ul, numele, titlul, localitatea și regimul de muncă în căutare; țara adăugată de API nu este o eroare.
3. Reia rularea: oferta prezentă nu trebuie încărcată din nou. Auditul și starea pending trebuie verificate.
4. Confirmă separat rulările `Scheduled` și modurile upload/delete; bifa verde din testele offline nu confirmă automatizarea sau publicarea.

La pregătirea inițială nu s-au publicat joburi, nu s-a modificat company core și nu s-a creat repository-ul public. Verificările reale de upload/indexare, Pages, About/topics și rulare programată rămân de făcut după publicarea repository-ului. Datele sursei se reverifică înainte de upload.

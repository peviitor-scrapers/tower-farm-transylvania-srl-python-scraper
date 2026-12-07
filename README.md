# TOWER FARM TRANSYLVANIA SRL — scraper Python

[![Automation Tests](https://github.com/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/actions/workflows/tests.yml/badge.svg)](https://github.com/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/actions/workflows/tests.yml)
[![Oportunitati si Cariere](https://github.com/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/actions/workflows/scraper.yml/badge.svg)](https://github.com/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/actions/workflows/scraper.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-blue)](CHANGELOG.md)
[![Test Results](https://img.shields.io/badge/test--results-HTML-9b59b6)](https://peviitor-scrapers.github.io/tower-farm-transylvania-srl-python-scraper/test-results/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![peviitor.ro](https://img.shields.io/website?url=https%3A%2F%2Fpeviitor.ro&label=peviitor.ro)](https://peviitor.ro/)
[![API](https://img.shields.io/website?url=https%3A%2F%2Fapi.peviitor.ro%2F&label=api.peviitor.ro)](https://api.peviitor.ro/)
[![GitHub Pages](https://img.shields.io/github/deployments/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/github-pages?label=GitHub%20Pages)](https://peviitor-scrapers.github.io/tower-farm-transylvania-srl-python-scraper/)

Ofertele **TOWER FARM TRANSYLVANIA SRL**, CUI **37723473**, din ANOFM pentru peviitor.ro.

## Sursă și reguli

API public ANOFM, filtrat exact după CUI; paginarea folosește un POST de căutare, fără modificarea sursei:

```text
https://mediere.anofm.ro/api/entity/vw_public_job_posting?rowCount=100&employer_tax_code=37723473
```

- Numai titlul, URL-ul oficial, compania/CUI și câmpurile opționale nepersonale confirmate.
- Răspunsul JSON este primit în memorie, apoi filtrat; descrierile, contactele, CV-urile și datele candidaților nu sunt salvate sau trimise.
- Oferte de maximum 180 de zile, neexpirate și fără zero posturi disponibile; un ID ANOFM produce un singur job.
- Auditul păstrează istoricul. O ofertă validă dispărută din peviitor poate fi republicată, după două căutări în aceeași rulare. O eroare API nu înseamnă absență.
- Curățarea șterge numai URL-uri auditate ale acestui scraper: expirare, zero posturi sau absență confirmată în ANOFM după minimum 24 de ore.

## Rulare

Python 3.11+, fără dependențe externe:

```console
python -m scripts.test_report
python scraper.py --dry-run
python scraper.py --upload
python -m src.validate_jobs --dry-run
```

Publicarea reală și ștergerea cer modurile explicite `--upload` și `--delete`. Datele de lucru sunt în `data/`, exclus din Git.

## Automatizare și prezentare

- **Oportunitati si Cariere**: zilnic 06:00 UTC; upload programat numai cu variabila repository `PEVIITOR_UPLOAD_ENABLED=true`.
- **Deep Validate Jobs**: zilnic 07:30 UTC, curățare activată; manual, `delete` este implicit false.
- **Automation Tests**, **GitHub Pages**, **Recovery from DISASTER** și **Template Sync Check** completează verificarea și mentenanța.
- Pages: **Settings → Pages → Source: GitHub Actions**. About: descrierea firmei, [adresa Pages](https://peviitor-scrapers.github.io/tower-farm-transylvania-srl-python-scraper/) și topics `job-seeker-ro-spider`, `peviitor-ro`.

[Verificări și stadiul publicării](docs/verification.md) · [Mentenanță și audit](docs/maintenance.md) · [Rapoarte HTML](https://peviitor-scrapers.github.io/tower-farm-transylvania-srl-python-scraper/test-results/)

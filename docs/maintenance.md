# Mentenanță TOWER FARM

## Firmă

Identitate verificată: TOWER FARM TRANSYLVANIA SRL, CUI 37723473. Se folosește cache curent de maximum 7 zile; altfel ANAF, apoi CUIScan. Dacă ambele nu răspund, cache-ul verificat poate fi folosit până la 30 de zile, marcat `stale`; configurația singură are status `unknown`. Conflictele de identitate și statusul inactiv opresc publicarea. Crearea/recuperarea firmei cere status activ din sursă proaspătă ori cache curent. Website/cariere nu se inventează; metadatele existente sunt păstrate.

## Audit și republicare

`data/uploaded_urls.txt` este istoric, nu o interdicție de republicare. Oferta trebuie să fie validă în ANOFM, să aibă pagină canonică accesibilă și să lipsească din două căutări peviitor din aceeași rulare. Dacă apare între verificări, este verificată și nu se mai face upload. Indexarea este confirmată înainte de audit; URL-ul nu este duplicat în audit. O eroare de căutare oprește uploadul.

`data/state.json` păstrează și publicările pending. `config/managed-urls.txt` este inițial gol: nu conține oferte încă nepublicate. După o publicare confirmată se pot înregistra aici URL-urile proprii verificate, pentru refacerea auditului pe runner. Nu copia auditul altei firme.

Pentru prima publicare se poate folosi workflow-ul manual cu `upload=true`; auditul este salvat în cache. O publicare locală păstrează auditul doar local până când URL-urile confirmate sunt transferate explicit în auditul inițial. Cache-ul GitHub poate expira: un URL fără audit nu este șters automat.

## Curățare

```console
python -m src.validate_jobs --dry-run
python -m src.validate_jobs --delete
```

**Deep Validate Jobs** rulează zilnic la 07:30 UTC cu ștergere. Vizează numai URL-urile ANOFM auditate, cu CUI/nume și `scraperFile` corecte. Expirarea sau zero posturi permit curățarea; dispariția din ANOFM cere două observații la minimum 24 de ore. Rețeaua indisponibilă, un HTTP 404 izolat sau datele ambigue nu autorizează ștergerea. Rezultatul este verificat în căutare. Raport: `data/deep-validation.json`.

## Recuperare și șablon

```console
python -m src.anaf --refresh
python -m src.recover_company --dry-run
python -m src.recover_company --apply
python -m scripts.check_template
```

**Recovery from DISASTER** este manual, `apply=false` implicit, și nu modifică joburile. **Template Sync Check** compară subfolderul Python configurat în `config/template.json`, săptămânal sau manual; avertizează fără să schimbe automat codul ori referința. Publicarea, curățarea și recuperarea împart grupul de concurență și cache-ul acestei firme.

Backendul peviitor a ignorat anterior `expirationdate` în verificările reperului. Nu presupune că data a fost stocată; verifică după publicare și păstrează curățarea după ANOFM.

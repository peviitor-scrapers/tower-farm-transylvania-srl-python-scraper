"""Company identity checks. Cache contains only CUI, legal name and status."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from .anofm import local_today
from .config import COMPANY_CIF, COMPANY_NAME, DATA_DIR
from .http_client import Client, ScraperError
from .peviitor import normalized_name
from .storage import write_json

ANAF_API = "https://webservicesp.anaf.ro/api/PlatitorTvaRest/v9/tva"
CUISCAN_API = "https://cuiscan.ro/api.php?action=company&cui=" + COMPANY_CIF
CACHE_DAYS = 7
STALE_DAYS = 30


class IdentityConflict(ScraperError):
    pass


def identity(cif, name, status):
    if str(cif) != COMPANY_CIF or normalized_name(name) != normalized_name(COMPANY_NAME):
        raise IdentityConflict("Company registry identity mismatch; review required.")
    if status not in ("active", "inactive"):
        raise ScraperError("Company registry status is unknown.")
    return {"cif": COMPANY_CIF, "company": COMPANY_NAME, "status": status}


def from_anaf(data):
    rows = data.get("found")
    if data.get("cod") != 200 or not isinstance(rows, list) or len(rows) != 1:
        raise ScraperError("ANAF did not return exactly one company.")
    general = rows[0].get("date_generale", {})
    inactive = rows[0].get("stare_inactiv", {})
    flag = inactive.get("statusInactivi")
    registration = str(general.get("stare_inregistrare", "")).upper()
    if type(flag) is not bool:
        raise ScraperError("ANAF inactive status is missing.")
    status = "inactive" if flag or inactive.get("dataRadiere") or "RADIAT" in registration else "active"
    return identity(general.get("cui"), general.get("denumire"), status)


def from_cuiscan(data):
    flag = data.get("activ")
    if type(flag) is not bool:
        raise ScraperError("CUIScan active status is missing.")
    return identity(data.get("cui"), data.get("denumire"), "active" if flag else "inactive")


def validate_company(*, data_dir=DATA_DIR, today=None, client=None, force=False):
    today = today or local_today()
    client = client or Client(timeout=10, attempts=1)
    path = Path(data_dir) / "anaf-cache.json"
    cached, age = None, None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        cached = identity(raw.get("cif"), raw.get("company"), raw.get("status"))
        checked = datetime.fromisoformat(raw["checked_at"]).date()
        age = (today - checked).days
        if age < 0 or raw.get("source") not in ("ANAF", "CUIScan"):
            cached = None
        else:
            cached.update({"source": raw["source"], "checked_at": raw["checked_at"]})
    except IdentityConflict:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ScraperError):
        cached = None
    if cached and age <= CACHE_DAYS and not force:
        return {**cached, "mode": "cache"}
    providers = [
        ("ANAF", lambda: from_anaf(client.json("POST", ANAF_API, [{"cui": int(COMPANY_CIF), "data": today.isoformat()}]))),
        ("CUIScan", lambda: from_cuiscan(client.json("GET", CUISCAN_API))),
    ]
    for source, fetch in providers:
        try:
            record = fetch()
        except IdentityConflict:
            raise  # Never hide a positive identity mismatch behind a fallback.
        except (ScraperError, KeyError, TypeError, AttributeError):
            continue
        record.update({"source": source, "checked_at": today.isoformat()})
        write_json(path, record)
        return {**record, "mode": "fresh"}
    if cached and age <= STALE_DAYS:
        return {**cached, "mode": "stale", "warning": "Registry unavailable; using previously verified cache."}
    return {"cif": COMPANY_CIF, "company": COMPANY_NAME, "status": "unknown",
            "source": "config", "mode": "config", "checked_at": None,
            "warning": "Registries unavailable; configured identity only, current status unverified."}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate TOWER FARM TRANSYLVANIA via ANAF/CUIScan; no peviitor writes.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args(argv)
    try:
        record = validate_company(data_dir=args.data_dir, force=args.refresh)
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0 if record["status"] == "active" else 1
    except (ScraperError, OSError) as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

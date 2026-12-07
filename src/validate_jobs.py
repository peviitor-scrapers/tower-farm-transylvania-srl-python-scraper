"""Deep ANOFM validation and explicitly requested, audit-scoped cleanup."""

import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .anofm import fetch_offers
from .config import ANOFM_JOB, COMPANY_CIF, COMPANY_NAME, DATA_DIR, SCRAPER_FILE
from .http_client import Client, ScraperError
from .peviitor import Peviitor, normalized_name
from .storage import Store, write_json


def source_status(offer, today):
    if str(offer.get("employer_tax_code")) != COMPANY_CIF:
        return "unknown"
    try:
        expiry = date.fromisoformat(str(offer["job_expiry_date"])[:10]) if offer.get("job_expiry_date") else None
        positions = offer.get("open_positions")
        if positions is not None and (isinstance(positions, bool) or str(int(positions)) != str(positions)):
            return "unknown"
        if expiry and expiry < today:
            return "expired"
        if positions is not None and int(positions) == 0:
            return "closed"
        if positions is not None and int(positions) < 0:
            return "unknown"
    except (ValueError, TypeError):
        return "unknown"
    return "active"


def validate(*, delete=False, data_dir=DATA_DIR, now=None, client=None, api=None):
    now = now or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        today = now.astimezone(ZoneInfo("Europe/Bucharest")).date()
    except ZoneInfoNotFoundError:
        today = now.astimezone().date()
    client = client or Client()
    api = api or Peviitor(client)
    company = api.company()
    if delete and (not company or company.get("scraperFile") != SCRAPER_FILE):
        raise ScraperError("Cleanup requires exact ownership of the company scraperFile.")
    # Source/pagination failure aborts before any deletion or missing observation.
    offers, _ = fetch_offers(client)
    if any(str(row.get("employer_tax_code")) != COMPANY_CIF for row in offers):
        raise ScraperError("ANOFM returned a different CUI; cleanup stopped.")
    source = {ANOFM_JOB + str(row["id"]): row for row in offers}
    existing = api.existing_jobs()
    store = Store(data_dir)
    history_path = Path(data_dir) / "deep-validation.json"
    try:
        history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {}
        if not isinstance(history, dict) or not isinstance(history.get("jobs", {}), dict):
            raise ValueError
    except (ValueError, OSError):
        raise ScraperError("Invalid deep-validation history; preserve and inspect it.") from None
    results = {}
    for url, indexed in existing.items():
        owned = (url in store.uploaded and re.fullmatch(re.escape(ANOFM_JOB) + r"[1-9][0-9]*", url)
                 and str(indexed.get("cif")) == COMPANY_CIF
                 and normalized_name(indexed.get("company")) == normalized_name(COMPANY_NAME))
        if not owned:
            results[url] = {"status": "skipped", "reason": "not_in_this_scrapers_audit_or_identity_mismatch"}
            continue
        row = source.get(url)
        status = source_status(row, today) if row else "missing"
        result = {"status": status, "deleted": False}
        if status == "active":
            try:
                client.check_url(url)
            except ScraperError:
                result["status"] = "unknown"  # Network/HTTP failure alone never permits deletion.
        if status == "missing":
            previous = history.get("jobs", {}).get(url, {})
            first = previous.get("first_missing_at", now.isoformat())
            try:
                elapsed = now - datetime.fromisoformat(first)
            except (ValueError, TypeError):
                raise ScraperError("Invalid missing-observation timestamp.") from None
            if elapsed < timedelta(0):
                raise ScraperError("Future missing-observation timestamp.")
            result.update({"first_missing_at": first, "confirmed_missing": elapsed >= timedelta(hours=24)})
        eligible = status in ("expired", "closed") or (status == "missing" and result["confirmed_missing"])
        result["delete_candidate"] = eligible
        results[url] = result
    # Save the plan first, so an interrupted cleanup is inspectable.
    report = {"checked_at": now.isoformat(), "dry_run": not delete, "jobs": results}
    write_json(history_path, report)
    if delete:
        for url, result in results.items():
            if not result.get("delete_candidate"):
                continue
            api.delete_one(existing[url])  # Rechecks identity and confirms disappearance.
            result["deleted"] = True
            write_json(history_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--delete", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(validate(delete=args.delete, data_dir=args.data_dir), indent=2, ensure_ascii=False))
        return 0
    except (ScraperError, OSError) as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

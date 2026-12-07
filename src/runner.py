import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .anofm import build_jobs, fetch_offers, local_today
from .anaf import validate_company
from .config import COMPANY_CIF, COMPANY_NAME, DATA_DIR, DEFAULT_MAX_AGE, JOB_FIELDS
from .http_client import Client, ScraperError
from .peviitor import Peviitor, matches
from .storage import Store, write_json


def run(*, upload=False, data_dir=DATA_DIR, max_age=DEFAULT_MAX_AGE, page_size=100,
        client=None, today=None, peviitor=None):
    client = client or Client()
    peviitor = peviitor or Peviitor(client)
    today = today or local_today()
    store = Store(data_dir)
    state = store.state
    state.update({"company": COMPANY_NAME, "cif": COMPANY_CIF, "dry_run": not upload,
                  "last_run": datetime.now(timezone.utc).isoformat(), "phase": "fetching",
                  "uploaded_this_run": 0, "verified_this_run": 0, "error": None})
    try:
        validation = validate_company(data_dir=data_dir, today=today)
        state["company_validation"] = validation
        if validation["status"] == "inactive":
            raise ScraperError("Company registry reports inactive; no jobs will be published.")
        offers, last_page = fetch_offers(client, page_size)
        jobs, rejected = build_jobs(offers, today, max_age)
        for job in jobs:
            client.check_url(job["url"])
        company = peviitor.company()
        existing = peviitor.existing_jobs()
        for job in jobs:
            if job["url"] in existing and not matches(existing[job["url"]], job):
                raise ScraperError("An existing ANOFM URL has a different title/company/CUI; manual review required.")
        # Recover an interrupted upload only after its presence is confirmed by search.
        pending = state.get("pending", [])
        if not isinstance(pending, list):
            raise ScraperError("Invalid pending state.")
        if upload:
            for old_job in list(pending):
                if (not isinstance(old_job, dict) or set(old_job) - JOB_FIELDS
                        or old_job.get("cif") != COMPANY_CIF or old_job.get("company") != COMPANY_NAME
                        or not isinstance(old_job.get("url"), str) or not old_job.get("title")):
                    raise ScraperError("Pending state belongs to another company or is malformed.")
                if matches(existing.get(old_job.get("url"), {}), old_job):
                    # Repeat the same optional-field checks as a fresh publication.
                    actual = peviitor.verify_one(old_job)
                    if old_job.get("expirationdate") and actual.get("expirationdate") != old_job["expirationdate"]:
                        state["expirationdate_persisted"] = False
                        state["warning"] = "Current peviitor upload may drop expirationdate; source expiry remains in data/jobs.json."
                    store.record_uploaded(old_job["url"])
                    pending.remove(old_job)
        # Audit records history, not current availability. An active source offer
        # missing from the index must remain eligible even after a past upload.
        candidates = [job for job in jobs if job["url"] not in existing]
        state.update({"fetched": len(offers), "last_page": last_page, "valid": len(jobs),
                      "rejected": rejected, "already_in_peviitor": sum(j["url"] in existing for j in jobs),
                      "previously_uploaded": sum(j["url"] in store.uploaded for j in jobs),
                      "planned_uploads": len(candidates),
                      "planned_republications": sum(j["url"] in store.uploaded for j in candidates),
                      "company_exists": company is not None,
                      "pending": pending, "phase": "preflight_complete"})
        write_json(Path(data_dir) / "jobs.json", jobs)
        write_json(Path(data_dir) / "upload-preview.json", candidates)
        store.save()
        # Ensure company core even when there are no new offers to publish.
        if upload:
            if company is None:
                if validation["status"] != "active" or validation["mode"] not in ("fresh", "cache"):
                    raise ScraperError("Company creation requires a fresh or current cached registry validation.")
                peviitor.save_company(None, today)
                # The API commits asynchronously; confirm before publishing any job.
                for attempt in range(3):
                    company = peviitor.company()
                    if company is not None:
                        break
                    import time
                    time.sleep(attempt + 1)
                if company is None:
                    raise ScraperError("Company creation was not confirmed; no jobs were uploaded.")
                state["company_exists"] = True
            for job in candidates:
                # Confirm absence again just before writing. A failed search is
                # not an empty index; a job that appeared meanwhile is verified.
                current = peviitor.existing_jobs().get(job["url"])
                if current is not None:
                    if not matches(current, job):
                        raise ScraperError("Job identity changed before publication; review required.")
                    peviitor.verify_one(job)
                    store.record_uploaded(job["url"])
                    pending[:] = [old for old in pending if old["url"] != job["url"]]
                    state["verified_this_run"] += 1
                    store.save()
                    continue
                pending[:] = [old for old in pending if old["url"] != job["url"]]
                pending.append(job)
                state["phase"] = "uploading"
                store.save()
                peviitor.upload_one(job)
                state["uploaded_this_run"] += 1
                actual = peviitor.verify_one(job)
                store.record_uploaded(job["url"])
                pending.remove(job)
                state["verified_this_run"] += 1
                if job.get("expirationdate") and actual.get("expirationdate") != job["expirationdate"]:
                    state["expirationdate_persisted"] = False
                    state["warning"] = "Current peviitor upload may drop expirationdate; source expiry remains in data/jobs.json."
                store.save()
        if upload and pending:
            raise ScraperError("An interrupted upload remains unresolved; pending state was preserved.")
        if upload and company is not None:
            peviitor.save_company(company, today)
        state["phase"] = "upload_complete" if upload else "dry_run_complete"
        state["uploaded_urls_total"] = len(store.uploaded)
        store.save()
        return {"state": state, "jobs": jobs, "upload_preview": candidates}
    except (ScraperError, OSError) as error:
        state.update({"phase": "failed", "error": str(error)})
        store.save()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="TOWER FARM TRANSYLVANIA SRL (37723473), ANOFM -> peviitor. Default: dry-run.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true", help="Create/check company, upload new jobs, verify indexing.")
    mode.add_argument("--dry-run", action="store_true", help="Read and validate only; no peviitor mutations (default).")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--max-age-days", type=int, default=DEFAULT_MAX_AGE)
    parser.add_argument("--page-size", type=int, default=100)
    args = parser.parse_args(argv)
    if args.max_age_days < 0 or not 1 <= args.page_size <= 100:
        parser.error("--max-age-days must be non-negative; --page-size must be between 1 and 100.")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = run(upload=args.upload, data_dir=args.data_dir,
                     max_age=args.max_age_days, page_size=args.page_size)
    except (ScraperError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.upload:
        print(f"UPLOAD finished: {result['state']['uploaded_this_run']} uploaded, "
              f"{result['state']['verified_this_run']} verified this run.")
    else:
        print("DRY RUN: no company/job was published to peviitor.")
    return 0

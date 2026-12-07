import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from .config import ANOFM_API, ANOFM_JOB, COMPANY_CIF, COMPANY_NAME, SOURCE_FIELDS
from .http_client import ScraperError

# Verified against ANOFM /api/entity/vw_public_work_regime, 2026-12-02.
# 1 Sediu; 2 La domiciliu; 3 Telemuncă; 4-6 explicitly named Hibrid.
WORKMODES = {1: "on-site", 2: "remote", 3: "remote", 4: "hybrid", 5: "hybrid", 6: "hybrid"}
PLACEHOLDERS = {"n/a", "na", "null", "none", "nespecificat", "-", "tbd"}


def local_today():
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        return datetime.now(ZoneInfo("Europe/Bucharest")).date()
    except ZoneInfoNotFoundError:
        # Windows without a tz database: use the workstation's local timezone.
        return datetime.now().astimezone().date()


def fetch_offers(client, page_size=100):
    offers, seen_ids = [], set()
    for page in range(1, 1001):
        response = client.json("POST", ANOFM_API, {
            "employer_tax_code": COMPANY_CIF, "current": page, "rowCount": page_size,
            "sort": {"id": "asc"},
        })
        rows, total = response.get("rows"), response.get("total")
        if (response.get("statusCode") != 200 or not isinstance(rows, list)
                or not isinstance(total, int) or isinstance(total, bool) or total < 0
                or response.get("current") != page):
            raise ScraperError("Unexpected ANOFM response/pagination; nothing will be published.")
        if any(not isinstance(row, dict) for row in rows):
            raise ScraperError("Malformed ANOFM row.")
        if not rows and len(offers) < total:
            raise ScraperError("ANOFM pagination stopped before all offers were received.")
        for row in rows:
            offer_id = str(row.get("id", ""))
            if not re.fullmatch(r"[1-9][0-9]*", offer_id) or offer_id in seen_ids:
                raise ScraperError("Invalid/repeated ANOFM ID; pagination cannot be trusted.")
            seen_ids.add(offer_id)
            offers.append({field: row.get(field) for field in SOURCE_FIELDS})
        if len(offers) >= total:
            if len(offers) != total:
                raise ScraperError("ANOFM total changed during retrieval; retry the run.")
            return offers, page
    raise ScraperError("ANOFM exceeded the pagination limit.")


def convert_offer(offer, *, today, max_age, scraped_at):
    if str(offer.get("employer_tax_code", "")).strip() != COMPANY_CIF:
        return None, "other_company"
    title = " ".join(str(offer.get("occupation") or "").split())
    if not 3 <= len(title) <= 200 or title.casefold() in PLACEHOLDERS or re.search(r"<[^>]*>", title):
        return None, "invalid_title"
    offer_id = str(offer.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]*", offer_id):
        return None, "invalid_id"
    try:
        created = date.fromisoformat(str(offer.get("created_at") or "")[:10])
    except ValueError:
        return None, "invalid_created_date"
    if not timedelta(0) <= today - created <= timedelta(days=max_age):
        return None, "outside_age_window"
    expiry = None
    if offer.get("job_expiry_date"):
        try:
            expiry = date.fromisoformat(str(offer["job_expiry_date"])[:10])
        except ValueError:
            return None, "invalid_expiry"
        if expiry < today:
            return None, "expired"
    positions = offer.get("open_positions")
    if positions is not None:
        try:
            if isinstance(positions, bool) or str(int(positions)) != str(positions):
                return None, "invalid_open_positions"
            if int(positions) <= 0:
                return None, "no_open_positions"
        except (TypeError, ValueError):
            return None, "invalid_open_positions"
    job = {"url": ANOFM_JOB + offer_id, "title": title, "company": COMPANY_NAME,
           "cif": COMPANY_CIF, "date": scraped_at, "status": "scraped"}
    locality = str(offer.get("address_locality_name") or "").split(">")[-1].strip()
    if locality and locality.casefold() not in PLACEHOLDERS:
        job["location"] = [{"PORUMBACU DE JOS": "Porumbacu de Jos"}.get(locality.upper(), locality.title())]
    workmode = WORKMODES.get(offer.get("work_regime_id"))
    if workmode:
        job["workmode"] = workmode
    if expiry:
        # End of the published date; source date is preserved verbatim in local reports.
        job["expirationdate"] = expiry.isoformat() + "T23:59:59Z"
    return job, None


def build_jobs(offers, today, max_age):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    jobs, rejected = [], Counter()
    for offer in offers:
        job, reason = convert_offer(offer, today=today, max_age=max_age, scraped_at=stamp)
        if job:
            jobs.append(job)
        else:
            rejected[reason] += 1
    return jobs, dict(rejected)

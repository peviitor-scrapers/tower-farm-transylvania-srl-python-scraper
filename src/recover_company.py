"""Manual company-core recovery; never uploads or deletes jobs."""

import argparse
import json
from pathlib import Path

from .anaf import validate_company
from .anofm import local_today
from .config import CAREER_PAGE, DATA_DIR, SCRAPER_FILE, WEBSITE
from .http_client import Client, ScraperError
from .peviitor import Peviitor
from .storage import write_json


def recover(*, apply=False, data_dir=DATA_DIR, today=None, api=None, validator=None):
    today = today or local_today()
    api = api or Peviitor(Client())
    validation = (validator or validate_company)(data_dir=data_dir, today=today)
    current = api.company()  # Includes CUI/name/status/scraper ownership checks.
    required = ["status", "scraperFile"]
    required += [key for key, value in (("website", WEBSITE), ("career", CAREER_PAGE)) if value]
    needed = current is None or any(not current.get(key) for key in required)
    report = {"dry_run": not apply, "validation": validation, "recovery_needed": needed, "recovered": False}
    if apply and needed:
        if validation["status"] != "active" or validation["mode"] not in ("fresh", "cache"):
            raise ScraperError("Recovery requires active company status from fresh/current cached registry data.")
        api.save_company(current, today)
        restored = api.company()
        if (not restored or restored.get("scraperFile") != SCRAPER_FILE
                or restored.get("status") != "activ"
                or any(not restored.get(key) for key in required)):
            raise ScraperError("Recovery was not confirmed in company core.")
        report["recovered"] = True
    write_json(Path(data_dir) / "recovery-report.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(recover(apply=args.apply, data_dir=args.data_dir), indent=2, ensure_ascii=False))
        return 0
    except (ScraperError, OSError) as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

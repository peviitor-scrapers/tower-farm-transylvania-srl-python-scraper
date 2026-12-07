"""Export only minimized job data for GitHub Pages; never copy raw API/state files."""

import json
import re
from pathlib import Path

from src.config import ANOFM_JOB, COMPANY_CIF, COMPANY_NAME, DATA_DIR, JOB_FIELDS, ROOT
from src.http_client import ScraperError
from src.storage import write_json


def build(data_dir=DATA_DIR, docs_dir=ROOT / "docs"):
    data_dir, docs_dir = Path(data_dir), Path(docs_dir)
    jobs = json.loads((data_dir / "jobs.json").read_text(encoding="utf-8"))
    state = json.loads((data_dir / "state.json").read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or state.get("phase") not in ("dry_run_complete", "upload_complete"):
        raise ScraperError("Pages export requires a successful scraper run.")
    public = []
    for job in jobs:
        if (not isinstance(job, dict) or job.get("cif") != COMPANY_CIF
                or job.get("company") != COMPANY_NAME
                or not re.fullmatch(re.escape(ANOFM_JOB) + r"[1-9][0-9]*", str(job.get("url", "")))
                or not isinstance(job.get("title"), str) or not job["title"].strip()):
            raise ScraperError("Pages export refused an invalid job identity or source URL.")
        public.append({key: value for key, value in job.items() if key in JOB_FIELDS})
    write_json(docs_dir / "jobs.json", {"updated_at": state.get("last_run"), "jobs": public})
    lines = ["# Oferte TOWER FARM TRANSYLVANIA SRL din ANOFM", "",
             f"Ultima verificare: {state.get('last_run', 'nespecificată')}", "",
             "Date colectate din ANOFM; lista nu confirmă publicarea fiecărei oferte în peviitor.", ""]
    for job in public:
        title = " ".join(job["title"].split()).replace("|", "\\|")
        lines.append(f"- [{title}]({job['url']})")
    if not public:
        lines.append("Nu au fost găsite oferte active la ultima verificare.")
    (docs_dir / "jobs.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return public


if __name__ == "__main__":
    print(f"Pages: {len(build())} offers exported with allowed fields only.")

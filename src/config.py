from pathlib import Path

COMPANY_CIF = "37723473"
COMPANY_NAME = "TOWER FARM TRANSYLVANIA SRL"
REPOSITORY = "tower-farm-transylvania-srl-python-scraper"
SCRAPER_FILE = REPOSITORY + "/scraper.py"
WEBSITE = None  # No company website has been verified; do not invent one.
CAREER_PAGE = None  # ANOFM is the source; no company careers page was verified.
IDENTITY_SOURCE = "https://cuiscan.ro/api.php?action=company&cui=37723473"
ANOFM_API = "https://mediere.anofm.ro/api/entity/vw_public_job_posting"
ANOFM_JOB = "https://mediere.anofm.ro/app/module/mediere/job/"
PEVIITOR_API = "https://api.peviitor.ro/v1"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_MAX_AGE = 180

# Only these fields survive the source response. Descriptions and contacts are dropped.
SOURCE_FIELDS = (
    "id", "employer_tax_code", "employer_name", "occupation", "created_at",
    "job_expiry_date", "address_locality_name", "work_regime_id", "open_positions",
)

JOB_FIELDS = frozenset({
    "url", "title", "company", "cif", "date", "status", "location",
    "workmode", "expirationdate",
})

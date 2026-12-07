"""Offline privacy checks. All test-only extra values are synthetic sentinels."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from src.anofm import build_jobs, fetch_offers
from src.config import ANOFM_API, COMPANY_CIF, COMPANY_NAME, JOB_FIELDS, SOURCE_FIELDS
from src.http_client import Client, ScraperError
from src.peviitor import Peviitor
from src.runner import main, run

SENTINELS = {
    "description": "DESCRIPTION_SENTINEL_DO_NOT_KEEP",
    "contact_name": "CONTACT_NAME_SENTINEL_DO_NOT_KEEP",
    "contact_email": "contact-sentinel@example.invalid",
    "contact_phone": "CONTACT_PHONE_SENTINEL_DO_NOT_KEEP",
    "candidate_name": "CANDIDATE_SENTINEL_DO_NOT_KEEP",
    "cv": "CV_SENTINEL_DO_NOT_KEEP",
    "applicant_data": "APPLICANT_SENTINEL_DO_NOT_KEEP",
    "address_street": "STREET_SENTINEL_DO_NOT_KEEP",
}


def offer(**changes):
    value = {
        "id": 3464821, "employer_tax_code": COMPANY_CIF, "employer_name": COMPANY_NAME,
        "occupation": "ÎNGRIJITOR ANIMALE", "created_at": "2026-12-07 13:33:07",
        "job_expiry_date": "2027-01-20", "address_locality_name": "Sibiu > PORUMBACU DE JOS > PORUMBACU DE JOS",
        "work_regime_id": 1, "open_positions": 2, **SENTINELS,
    }
    value.update(changes)
    return value


class SourceClient:
    def __init__(self):
        self.calls = []

    def json(self, method, url, body=None):
        self.calls.append((method, url, body))
        if url != ANOFM_API or method != "POST":
            raise AssertionError("Only the read-only ANOFM search is allowed in this fake.")
        return {"statusCode": 200, "current": 1, "total": 1, "rows": [offer()]}

    def check_url(self, url):
        self.calls.append(("GET", url, None))


class ReadOnlyPeviitor:
    def company(self):
        return None

    def existing_jobs(self):
        return {}

    def save_company(self, *args):
        raise AssertionError("Company mutation is forbidden in dry-run.")

    def upload_one(self, *args):
        raise AssertionError("Job publication is forbidden in dry-run.")


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        registry = patch("src.runner.validate_company", return_value={
            "cif": COMPANY_CIF, "company": COMPANY_NAME, "status": "active", "mode": "fresh", "source": "test"})
        registry.start()
        self.addCleanup(registry.stop)

    def assert_no_extras(self, value):
        serialized = json.dumps(value, ensure_ascii=False)
        for field, sentinel in SENTINELS.items():
            with self.subTest(field=field):
                self.assertNotIn(sentinel, serialized)
                self.assertNotIn('"' + field + '"', serialized)

    def test_complete_http_response_is_filtered_before_returning_offers(self):
        payload = json.dumps({"statusCode": 200, "current": 1, "total": 1, "rows": [offer()]}).encode()
        with patch("src.http_client.urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(payload)):
            raw = Client().json("POST", ANOFM_API, {})
            self.assertEqual(raw["rows"][0]["contact_name"], SENTINELS["contact_name"])
            offers, _ = fetch_offers(Client())
        self.assertEqual(set(offers[0]), set(SOURCE_FIELDS))
        self.assert_no_extras(offers)

    def test_source_fetch_returns_only_allowlisted_fields(self):
        offers, _ = fetch_offers(SourceClient())
        self.assertEqual(len(offers), 1)
        self.assert_no_extras(offers)

    def test_job_payload_is_allowlisted_and_has_no_descriptions_or_contacts(self):
        jobs, rejected = build_jobs([offer()], date(2026, 12, 7), 180)
        self.assertEqual(rejected, {})
        self.assertEqual(len(jobs), 1)  # Two vacancies are still one ANOFM offer.
        self.assertEqual(set(jobs[0]), JOB_FIELDS)
        self.assert_no_extras(jobs)

    def test_dry_run_persisted_files_are_minimized(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run(client=SourceClient(), peviitor=ReadOnlyPeviitor(),
                         today=date(2026, 12, 7), data_dir=directory)
            self.assertEqual(result["state"]["valid"], 1)
            self.assertEqual(result["state"]["uploaded_this_run"], 0)
            self.assert_no_extras(result)
            for path in Path(directory).iterdir():
                self.assert_no_extras(json.loads(path.read_text(encoding="utf-8")))
            self.assertFalse((Path(directory) / "uploaded_urls.txt").exists())

    def test_cli_stdout_and_stderr_do_not_leak_source_extras(self):
        with tempfile.TemporaryDirectory() as directory:
            out, err = io.StringIO(), io.StringIO()
            with patch("src.runner.Client", return_value=SourceClient()), \
                    patch("src.runner.Peviitor", return_value=ReadOnlyPeviitor()), \
                    patch("src.runner.local_today", return_value=date(2026, 12, 7)), \
                    redirect_stdout(out), redirect_stderr(err):
                code = main(["--dry-run", "--data-dir", directory])
            self.assertEqual(code, 0)
            for sentinel in SENTINELS.values():
                self.assertNotIn(sentinel, out.getvalue() + err.getvalue())

    def test_upload_boundary_refuses_unexpected_fields_before_any_request(self):
        client = Mock()
        job = build_jobs([offer()], date(2026, 12, 7), 180)[0][0]
        for field, value in SENTINELS.items():
            with self.subTest(field=field), self.assertRaises(ScraperError):
                Peviitor(client).upload_one({**job, field: value})
        client.json.assert_not_called()


if __name__ == "__main__":
    unittest.main()

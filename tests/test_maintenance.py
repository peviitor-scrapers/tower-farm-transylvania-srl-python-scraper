"""Offline checks for registry validation, cleanup, recovery and template monitoring."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.check_template import check
from src.anaf import IdentityConflict, from_anaf, validate_company
from src.config import COMPANY_CIF, COMPANY_NAME, SCRAPER_FILE
from src.http_client import ScraperError
from src.peviitor import Peviitor
from src.recover_company import recover
from src.runner import run
from src.storage import Store, write_json
from src.validate_jobs import validate
from test_privacy import SENTINELS, SourceClient, offer
from test_scraper import PublishingFake, job

TODAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 14, tzinfo=timezone.utc)
ACTIVE = {"cif": COMPANY_CIF, "company": COMPANY_NAME, "status": "active", "mode": "fresh", "source": "test"}


def registry_payload(**changes):
    return {"cui": int(COMPANY_CIF), "denumire": COMPANY_NAME, "activ": True, **SENTINELS, **changes}


def cache(directory, checked="2026-12-06", **changes):
    write_json(Path(directory)/"anaf-cache.json", {"cif": COMPANY_CIF, "company": COMPANY_NAME,
               "status": "active", "source": "ANAF", "checked_at": checked, **changes})


class RegistryTests(unittest.TestCase):
    def test_fresh_cache_avoids_network(self):
        with tempfile.TemporaryDirectory() as directory:
            cache(directory)
            client = Mock()
            self.assertEqual(validate_company(data_dir=directory, today=TODAY, client=client)["mode"], "cache")
            client.json.assert_not_called()

    def test_cuiscan_fallback_cache_does_not_store_raw_fields(self):
        client = Mock()
        client.json.side_effect = [ScraperError("Unavailable"), registry_payload()]
        with tempfile.TemporaryDirectory() as directory:
            result = validate_company(data_dir=directory, today=TODAY, client=client)
            self.assertEqual((result["source"], result["mode"]), ("CUIScan", "fresh"))
            saved = (Path(directory)/"anaf-cache.json").read_text(encoding="utf-8")
            self.assertEqual(set(json.loads(saved)), {"cif", "company", "status", "source", "checked_at"})
            for value in SENTINELS.values():
                self.assertNotIn(value, saved)

    def test_stale_cache_is_bounded_and_config_fallback_is_unverified(self):
        client = Mock()
        client.json.side_effect = ScraperError("Unavailable")
        for checked, mode, status in [("2026-11-20", "stale", "active"), ("2025-01-01", "config", "unknown")]:
            with self.subTest(checked=checked), tempfile.TemporaryDirectory() as directory:
                cache(directory, checked)
                result = validate_company(data_dir=directory, today=TODAY, client=client)
                self.assertEqual((result["mode"], result["status"]), (mode, status))
                self.assertIn("warning", result)

    def test_identity_conflict_is_never_hidden_by_fallback(self):
        client = Mock()
        client.json.side_effect = [ScraperError("Unavailable"), registry_payload(cui=12345678)]
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(IdentityConflict):
            validate_company(data_dir=directory, today=TODAY, client=client)

    def test_missing_status_is_not_assumed_active(self):
        with self.assertRaises(ScraperError):
            from_anaf({"cod": 200, "found": [{"date_generale": {"cui": COMPANY_CIF, "denumire": COMPANY_NAME}}]})

    def test_official_anaf_identity_and_inactive_flag(self):
        record = from_anaf({"cod": 200, "found": [{"date_generale": {"cui": COMPANY_CIF, "denumire": "TOWER FARM TRANSYLVANIA S.R.L."},
                                                    "stare_inactiv": {"statusInactivi": True}}]})
        self.assertEqual(record["status"], "inactive")

    def test_inactive_company_blocks_pipeline_before_upload(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory, patch("src.runner.validate_company", return_value={**ACTIVE, "status": "inactive"}):
            with self.assertRaises(ScraperError):
                run(upload=True, data_dir=directory, today=TODAY, client=SourceClient(), peviitor=api)
        self.assertNotIn("upload", api.events)

    def test_unverified_fallback_does_not_create_company(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory, patch("src.runner.validate_company", return_value={**ACTIVE, "status": "unknown", "mode": "config"}):
            with self.assertRaises(ScraperError):
                run(upload=True, data_dir=directory, today=TODAY, client=SourceClient(), peviitor=api)
        self.assertNotIn("save_company", api.events)


class MaintenanceApi(PublishingFake):
    def __init__(self):
        super().__init__()
        self.company_record = {"id": COMPANY_CIF, "company": COMPANY_NAME, "status": "activ", "scraperFile": SCRAPER_FILE}
        self.jobs[job()["url"]] = job()
        self.deleted = []

    def delete_one(self, value):
        self.deleted.append(value["url"])
        self.jobs.pop(value["url"])


def source(rows):
    client = SourceClient()
    client.json = Mock(return_value={"statusCode": 200, "current": 1, "total": len(rows), "rows": rows})
    return client


class CleanupTests(unittest.TestCase):
    def test_http_failure_does_not_authorize_deletion(self):
        api = MaintenanceApi()
        client = source([offer()])
        client.check_url = Mock(side_effect=ScraperError("HTTP unavailable"))
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            report = validate(delete=True, data_dir=directory, now=NOW, client=client, api=api)
        self.assertEqual(report["jobs"][job()["url"]]["status"], "unknown")
        self.assertEqual(api.deleted, [])

    def test_company_owned_by_another_scraper_stops_cleanup(self):
        api = MaintenanceApi()
        api.company_record["scraperFile"] = "another/scraper.py"
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
            validate(delete=True, data_dir=directory, now=NOW, client=source([]), api=api)
        self.assertEqual(api.deleted, [])

    def test_expired_owned_job_is_only_a_candidate_in_dry_run(self):
        api = MaintenanceApi()
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            report = validate(data_dir=directory, now=NOW, client=source([offer(job_expiry_date="2026-12-06")]), api=api)
            self.assertTrue(report["jobs"][job()["url"]]["delete_candidate"])
            self.assertEqual(api.deleted, [])

    def test_explicit_cleanup_deletes_only_audited_own_jobs(self):
        api = MaintenanceApi()
        foreign = {**job(), "url": "https://example.invalid/job", "cif": "other"}
        api.jobs[foreign["url"]] = foreign
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            validate(delete=True, data_dir=directory, now=NOW, client=source([offer(open_positions=0)]), api=api)
            self.assertEqual(api.deleted, [job()["url"]])
            self.assertIn(foreign["url"], api.jobs)
            self.assertIn(job()["url"], Store(directory).uploaded)

    def test_missing_requires_an_independent_observation_after_24_hours(self):
        api = MaintenanceApi()
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            for when in [NOW, NOW + timedelta(hours=1)]:
                validate(delete=True, data_dir=directory, now=when, client=source([]), api=api)
                self.assertEqual(api.deleted, [])
            validate(delete=True, data_dir=directory, now=NOW+timedelta(days=1), client=source([]), api=api)
            self.assertEqual(api.deleted, [job()["url"]])

    def test_no_audit_means_no_cleanup_even_for_expired_job(self):
        api = MaintenanceApi()
        with tempfile.TemporaryDirectory() as directory:
            validate(delete=True, data_dir=directory, now=NOW, client=source([offer(job_expiry_date="2026-12-06")]), api=api)
        self.assertEqual(api.deleted, [])

    def test_source_outage_or_malformed_status_never_deletes(self):
        for rows in [None, [offer(job_expiry_date="bad-date")]]:
            api = MaintenanceApi()
            client = source(rows or [])
            if rows is None:
                client.json.side_effect = ScraperError("Source unavailable")
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as directory:
                Store(directory).record_uploaded(job()["url"])
                if rows is None:
                    with self.assertRaises(ScraperError):
                        validate(delete=True, data_dir=directory, now=NOW, client=client, api=api)
                else:
                    validate(delete=True, data_dir=directory, now=NOW, client=client, api=api)
            self.assertEqual(api.deleted, [])

    def test_delete_api_checks_identity_and_verifies_disappearance(self):
        api = Peviitor(Mock())
        api.company = Mock(return_value={"scraperFile": SCRAPER_FILE})
        api.existing_jobs = Mock(side_effect=[{job()["url"]: job()}, {}])
        api.client.json.return_value = {"success": True, "count": 1}
        api.delete_one(job())
        method, _, body = api.client.json.call_args.args
        self.assertEqual((method, body), ("DELETE", {"url": job()["url"]}))
        api.client.json.reset_mock()
        with self.assertRaises(ScraperError):
            api.delete_one({**job(), "cif": "other"})
        api.client.json.assert_not_called()


class RecoveryTests(unittest.TestCase):
    def test_recovery_is_not_successful_until_confirmed(self):
        api = Mock()
        api.company.return_value = None
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
            recover(apply=True, data_dir=directory, today=TODAY, api=api, validator=Mock(return_value=ACTIVE))

    def test_dry_run_does_not_write_to_company_core(self):
        api = Mock()
        api.company.return_value = None
        with tempfile.TemporaryDirectory() as directory:
            report = recover(data_dir=directory, today=TODAY, api=api, validator=Mock(return_value=ACTIVE))
        self.assertTrue(report["recovery_needed"])
        api.save_company.assert_not_called()
        api.upload_one.assert_not_called()

    def test_recovery_requires_trusted_status_and_confirms_company(self):
        for validation in [{**ACTIVE, "status": "inactive"}, {**ACTIVE, "mode": "stale"}, {**ACTIVE, "mode": "config"}]:
            api = Mock()
            api.company.return_value = None
            with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
                recover(apply=True, data_dir=directory, today=TODAY, api=api, validator=Mock(return_value=validation))
            api.save_company.assert_not_called()
        api = Mock()
        api.company.side_effect = [None, {"scraperFile": SCRAPER_FILE, "status": "activ", "website": ["https://example.invalid"], "career": ["https://example.invalid/careers"]}]
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(recover(apply=True, data_dir=directory, today=TODAY, api=api, validator=Mock(return_value=ACTIVE))["recovered"])
        api.save_company.assert_called_once()
        api.upload_one.assert_not_called()

    def test_company_recovery_fills_empty_fields_without_replacing_brand(self):
        client = Mock()
        client.json.return_value = {"success": True, "id": COMPANY_CIF}
        with patch("src.peviitor.WEBSITE", "https://example.invalid"), \
                patch("src.peviitor.CAREER_PAGE", "https://example.invalid/careers"):
            Peviitor(client).save_company({"brand": "Brand", "website": [], "career": []}, TODAY)
        payload = client.json.call_args.args[2]
        self.assertEqual(payload["brand"], "Brand")
        self.assertTrue(payload["website"])
        self.assertTrue(payload["career"])

    def test_unverified_optional_website_and_careers_are_not_invented(self):
        client = Mock()
        client.json.return_value = {"success": True, "id": COMPANY_CIF}
        Peviitor(client).save_company(None, TODAY)
        payload = client.json.call_args.args[2]
        self.assertNotIn("website", payload)
        self.assertNotIn("career", payload)

    def test_recovery_does_not_require_unverified_optional_metadata(self):
        api = Mock()
        api.company.return_value = {"scraperFile": SCRAPER_FILE, "status": "activ"}
        with tempfile.TemporaryDirectory() as directory:
            report = recover(apply=True, data_dir=directory, today=TODAY, api=api,
                             validator=Mock(return_value=ACTIVE))
        self.assertFalse(report["recovery_needed"])
        api.save_company.assert_not_called()


class TemplateTests(unittest.TestCase):
    def test_only_python_subtree_change_triggers_review_and_baseline_is_not_modified(self):
        config = {"repository":"peviitor-scrapers/Brewtality-3-16", "branch":"main", "path":"scraper-py",
                  "reviewed_commit":"a"*40, "reviewed_tree":"b"*40}
        for latest, changed in [("b"*40, False), ("c"*40, True)]:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory)/"template.json"
                write_json(path, config)
                original = path.read_bytes()
                client = Mock()
                client.json.return_value = {"tree":[{"path":"scraper-py", "type":"tree", "sha":latest}]}
                result = check(config_path=path, data_dir=Path(directory)/"data", client=client)
                self.assertEqual(result["updates_available"], changed)
                self.assertEqual(path.read_bytes(), original)

    def test_missing_reference_subtree_is_a_failure_not_up_to_date(self):
        client = Mock()
        client.json.return_value = {"tree": []}
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
            check(data_dir=directory, client=client)

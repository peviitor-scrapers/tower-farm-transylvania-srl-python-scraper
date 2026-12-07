"""Offline source, API and interrupted-publication checks; no real API writes."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from src.anofm import build_jobs, fetch_offers
from src.config import ANOFM_API, COMPANY_CIF, COMPANY_NAME, PEVIITOR_API, SCRAPER_FILE
from src.http_client import HTTPFailure, ScraperError
from src.peviitor import Peviitor
from src.runner import run
from src.storage import Store
from test_privacy import ReadOnlyPeviitor, SourceClient, offer

TODAY = date(2026, 12, 7)


def job():
    return build_jobs([offer()], TODAY, 180)[0][0]


class SourceTests(unittest.TestCase):
    def test_invalid_offers_are_rejected_without_inventing_values(self):
        cases = [
            ({"employer_tax_code": "99999999"}, "other_company"),
            ({"occupation": "<p>Job</p>"}, "invalid_title"),
            ({"occupation": "N/A"}, "invalid_title"),
            ({"occupation": ""}, "invalid_title"),
            ({"id": "../other-company"}, "invalid_id"),
            ({"created_at": "2026-12-08"}, "outside_age_window"),
            ({"created_at": "2026-01-01"}, "outside_age_window"),
            ({"created_at": None}, "invalid_created_date"),
            ({"job_expiry_date": "2026-12-06"}, "expired"),
            ({"job_expiry_date": "invalid"}, "invalid_expiry"),
            ({"open_positions": 0}, "no_open_positions"),
            ({"open_positions": "invalid"}, "invalid_open_positions"),
        ]
        for changes, reason in cases:
            with self.subTest(changes=changes):
                jobs, rejected = build_jobs([offer(**changes)], TODAY, 180)
                self.assertEqual(jobs, [])
                self.assertEqual(rejected, {reason: 1})

    def test_expiry_today_is_still_valid_and_unknown_optional_values_are_omitted(self):
        jobs, rejected = build_jobs([offer(job_expiry_date=TODAY.isoformat(),
                                          work_regime_id=999, address_locality_name=None)], TODAY, 180)
        self.assertEqual(rejected, {})
        self.assertNotIn("workmode", jobs[0])
        self.assertNotIn("location", jobs[0])
        self.assertNotIn("salary", jobs[0])

    def test_pagination_fetches_every_offer_and_filters_by_cui_each_time(self):
        client = Mock()
        client.json.side_effect = [
            {"statusCode": 200, "current": 1, "total": 2, "rows": [offer()]},
            {"statusCode": 200, "current": 2, "total": 2, "rows": [offer(id=3464822)]},
        ]
        offers, page = fetch_offers(client, page_size=1)
        self.assertEqual((len(offers), page), (2, 2))
        for index, call in enumerate(client.json.call_args_list, start=1):
            self.assertEqual(call.args[:2], ("POST", ANOFM_API))
            self.assertEqual(call.args[2]["employer_tax_code"], COMPANY_CIF)
            self.assertEqual(call.args[2]["current"], index)

    def test_pagination_refuses_repeated_page_or_id_or_missing_rows(self):
        for second in [
            {"statusCode": 200, "current": 1, "total": 2, "rows": [offer(id=2)]},
            {"statusCode": 200, "current": 2, "total": 2, "rows": [offer()]},
            {"statusCode": 200, "current": 2, "total": 2, "rows": []},
        ]:
            with self.subTest(second=second):
                client = Mock()
                client.json.side_effect = [
                    {"statusCode": 200, "current": 1, "total": 2, "rows": [offer()]}, second,
                ]
                with self.assertRaises(ScraperError):
                    fetch_offers(client, page_size=1)


class ApiTests(unittest.TestCase):
    def test_only_the_documented_no_jobs_response_means_empty_search(self):
        client = Mock()
        client.json.side_effect = HTTPFailure(404, "test", "No jobs found")
        self.assertEqual(Peviitor(client).existing_jobs(), {})
        for status, detail in [(404, "Unknown route"), (503, "No jobs found")]:
            client.json.side_effect = HTTPFailure(status, "test", detail)
            with self.assertRaises(HTTPFailure):
                Peviitor(client).existing_jobs()

    def test_search_reads_additional_pages(self):
        client = Mock()
        client.json.side_effect = [
            {"response": {"numFound": 2, "docs": [{"url": "first"}]}},
            {"response": {"numFound": 2, "docs": [{"url": "second"}]}},
        ]
        self.assertEqual(set(Peviitor(client).existing_jobs()), {"first", "second"})
        self.assertIn("page=2", client.json.call_args.args[1])

    def test_company_identity_and_scraper_ownership_are_checked(self):
        base = {"id": COMPANY_CIF, "company": COMPANY_NAME, "status": "activ"}
        for changes in [{"id": "other"}, {"company": "OTHER SA"},
                        {"status": "inactiv"}, {"scraperFile": "another/scraper.py"}]:
            with self.subTest(changes=changes):
                client = Mock()
                client.json.return_value = {"success": True, "data": [{**base, **changes}]}
                with self.assertRaises(ScraperError):
                    Peviitor(client).company()

    def test_company_replacement_preserves_existing_metadata(self):
        client = Mock()
        client.json.return_value = {"success": True, "id": COMPANY_CIF}
        original = {"id": COMPANY_CIF, "company": COMPANY_NAME, "brand": "Brand",
                    "group": "Group", "location": ["Porumbacu de Jos"],
                    "website": ["https://example.invalid"], "career": ["https://example.invalid/careers/"]}
        Peviitor(client).save_company(original, TODAY)
        method, url, payload = client.json.call_args.args
        self.assertEqual((method, url), ("PUT", PEVIITOR_API + "/firme/company/add/"))
        for field in ("brand", "group", "location", "website", "career"):
            self.assertEqual(payload[field], original[field])
        self.assertEqual(payload["scraperFile"], SCRAPER_FILE)
        self.assertNotIn("lastScraped", original)

    def test_upload_must_accept_exactly_one_job(self):
        for response in [{"success": True, "count": 0}, {"success": True, "count": 2},
                         {"success": True, "count": True}, {"success": False, "count": 1}]:
            with self.subTest(response=response):
                client = Mock()
                client.json.return_value = response
                with self.assertRaises(ScraperError):
                    Peviitor(client).upload_one(job())

    def test_verification_requires_identity_and_optional_location_and_workmode(self):
        expected = job()
        for changes in [{"cif": "other"}, {"title": "OTHER"}, {"location": []}, {"workmode": "remote"}]:
            with self.subTest(changes=changes):
                api = Peviitor(Mock())
                api.existing_jobs = Mock(return_value={expected["url"]: {**expected, **changes}})
                with self.assertRaises(ScraperError):
                    api.verify_one(expected, attempts=1)

    def test_known_expiration_limitation_does_not_hide_other_verification(self):
        expected = job()
        actual = {key: value for key, value in expected.items() if key != "expirationdate"}
        api = Peviitor(Mock())
        api.existing_jobs = Mock(return_value={expected["url"]: actual})
        self.assertEqual(api.verify_one(expected, attempts=1), actual)

    def test_verification_accepts_country_enrichment_but_requires_submitted_city(self):
        expected = job()
        api = Peviitor(Mock())
        actual = {**expected, "location": ["Porumbacu de Jos", "Romania"]}
        api.existing_jobs = Mock(return_value={expected["url"]: actual})
        self.assertEqual(api.verify_one(expected, attempts=1), actual)
        api.existing_jobs.return_value = {expected["url"]: {**actual, "location": ["București", "Romania"]}}
        with self.assertRaises(ScraperError):
            api.verify_one(expected, attempts=1)


class PublishingFake:
    """In-memory destination, independent of production peviitor."""

    def __init__(self):
        self.events = []
        self.company_record = None
        self.jobs = {}
        self.fail_verification = False

    def company(self):
        self.events.append("check_company")
        return self.company_record

    def existing_jobs(self):
        self.events.append("search")
        return self.jobs.copy()

    def save_company(self, current, today):
        self.events.append("save_company")
        self.company_record = {"id": COMPANY_CIF, "company": COMPANY_NAME, "status": "activ"}

    def upload_one(self, value):
        if self.company_record is None:
            raise AssertionError("Company must be confirmed before upload.")
        self.events.append("upload")
        self.jobs[value["url"]] = dict(value)

    def verify_one(self, value):
        self.events.append("verify")
        if self.fail_verification:
            raise ScraperError("Simulated indexing delay")
        return self.jobs[value["url"]]


class RunnerTests(unittest.TestCase):
    def setUp(self):
        registry = patch("src.runner.validate_company", return_value={
            "cif": COMPANY_CIF, "company": COMPANY_NAME, "status": "active", "mode": "fresh", "source": "test"})
        registry.start()
        self.addCleanup(registry.stop)

    def test_upload_creates_company_then_verifies_and_records_audit(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            result = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertLess(api.events.index("save_company"), api.events.index("upload"))
            self.assertEqual(result["state"]["verified_this_run"], 1)
            audit = (Path(directory) / "uploaded_urls.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(audit, [job()["url"]])
            self.assertEqual(result["state"]["pending"], [])
            second = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(second["state"]["planned_uploads"], 0)
            self.assertEqual(api.events.count("upload"), 1)

    def test_interrupted_upload_is_recovered_without_second_publication(self):
        api = PublishingFake()
        api.fail_verification = True
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ScraperError):
                run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            state = json.loads((Path(directory) / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["pending"]), 1)
            self.assertFalse((Path(directory) / "uploaded_urls.txt").exists())
            api.fail_verification = False
            resumed = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(api.events.count("upload"), 1)
            self.assertEqual(resumed["state"]["pending"], [])
            self.assertEqual(resumed["state"]["uploaded_urls_total"], 1)

    def test_audited_active_offer_is_republished_when_missing_without_duplicating_audit(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            store.record_uploaded(job()["url"])
            result = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(result["state"]["planned_uploads"], 1)
            self.assertEqual(result["state"]["planned_republications"], 1)
            self.assertEqual(api.events.count("upload"), 1)
            self.assertEqual(result["state"]["verified_this_run"], 1)
            audit = (Path(directory) / "uploaded_urls.txt").read_text().splitlines()
            self.assertEqual(audit, [job()["url"]])
            second = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(second["state"]["planned_uploads"], 0)
            self.assertEqual(api.events.count("upload"), 1)

    def test_job_lost_after_publication_is_restored_and_next_run_skips_it(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            api.jobs.clear()  # Simulate disappearance from the destination only.
            result = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(result["state"]["planned_republications"], 1)
            self.assertEqual(api.events.count("upload"), 2)
            self.assertEqual(len(api.jobs), 1)
            run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(api.events.count("upload"), 2)
            self.assertEqual((Path(directory) / "uploaded_urls.txt").read_text().splitlines(), [job()["url"]])

    def test_second_search_prevents_upload_if_job_appears_meanwhile(self):
        class AppearingJob(PublishingFake):
            searches = 0

            def existing_jobs(self):
                self.searches += 1
                if self.searches > 1:
                    self.jobs[job()["url"]] = job()
                return self.jobs.copy()

        api = AppearingJob()
        with tempfile.TemporaryDirectory() as directory:
            result = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertNotIn("upload", api.events)
            self.assertEqual(result["state"]["verified_this_run"], 1)
            self.assertEqual(Store(directory).uploaded, {job()["url"]})

    def test_second_search_failure_does_not_authorize_republication(self):
        api = PublishingFake()
        api.existing_jobs = Mock(side_effect=[{}, HTTPFailure(503, "test", "Unavailable")])
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            with self.assertRaises(HTTPFailure):
                run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertNotIn("upload", api.events)

    def test_expired_audited_offer_is_never_republished(self):
        source = SourceClient()
        source.json = Mock(return_value={"statusCode": 200, "current": 1, "total": 1,
                                         "rows": [offer(job_expiry_date="2026-12-06")]})
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            result = run(upload=True, data_dir=directory, client=source, peviitor=api, today=TODAY)
            self.assertEqual(result["state"]["planned_uploads"], 0)
            self.assertNotIn("upload", api.events)

    def test_dry_run_previews_republication_without_mutation(self):
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).record_uploaded(job()["url"])
            result = run(data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertEqual(result["state"]["planned_republications"], 1)
            self.assertNotIn("save_company", api.events)
            self.assertNotIn("upload", api.events)

    def test_recovery_keeps_pending_when_optional_field_verification_still_fails(self):
        api = PublishingFake()
        api.fail_verification = True
        with tempfile.TemporaryDirectory() as directory:
            for attempt in range(2):
                with self.subTest(attempt=attempt), self.assertRaises(ScraperError):
                    run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            state = json.loads((Path(directory) / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["pending"]), 1)
            self.assertEqual(api.events.count("upload"), 1)
            self.assertFalse((Path(directory) / "uploaded_urls.txt").exists())

    def test_company_identity_conflict_aborts_before_upload(self):
        api = PublishingFake()
        expected = job()
        api.jobs[expected["url"]] = {**expected, "cif": "other"}
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
            run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
        self.assertNotIn("upload", api.events)

    def test_unavailable_job_page_prevents_mutation(self):
        source = SourceClient()
        source.check_url = Mock(side_effect=ScraperError("Unavailable job page"))
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ScraperError):
            run(upload=True, data_dir=directory, client=source, peviitor=api, today=TODAY)
        self.assertNotIn("save_company", api.events)
        self.assertNotIn("upload", api.events)

    def test_no_active_offer_ensures_company_without_upload(self):
        source = SourceClient()
        source.json = Mock(return_value={"statusCode": 200, "current": 1, "total": 0, "rows": []})
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            result = run(upload=True, data_dir=directory, client=source, peviitor=api, today=TODAY)
            self.assertEqual(result["jobs"], [])
            self.assertTrue(result["state"]["company_exists"])
        self.assertIn("save_company", api.events)
        self.assertNotIn("upload", api.events)

    def test_missing_company_is_restored_when_job_is_already_indexed(self):
        api = PublishingFake()
        expected = job()
        api.jobs[expected["url"]] = expected
        with tempfile.TemporaryDirectory() as directory:
            result = run(upload=True, data_dir=directory, client=SourceClient(), peviitor=api, today=TODAY)
            self.assertTrue(result["state"]["company_exists"])
            self.assertEqual(result["state"]["planned_uploads"], 0)
        self.assertIn("save_company", api.events)
        self.assertNotIn("upload", api.events)

    def test_dry_run_without_offers_does_not_create_company(self):
        source = SourceClient()
        source.json = Mock(return_value={"statusCode": 200, "current": 1, "total": 0, "rows": []})
        api = PublishingFake()
        with tempfile.TemporaryDirectory() as directory:
            run(data_dir=directory, client=source, peviitor=api, today=TODAY)
        self.assertNotIn("save_company", api.events)

    def test_corrupt_state_is_preserved_instead_of_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text("{invalid", encoding="utf-8")
            with self.assertRaises(ScraperError):
                run(data_dir=directory, client=SourceClient(), peviitor=ReadOnlyPeviitor(), today=TODAY)
            self.assertEqual(path.read_text(encoding="utf-8"), "{invalid")


if __name__ == "__main__":
    unittest.main()

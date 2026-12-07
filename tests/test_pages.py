"""The public page must not expose raw API fields or operational state."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.build_pages import build
from src.anofm import build_jobs
from src.http_client import ScraperError
from src.storage import write_json
from test_privacy import SENTINELS, offer


class PagesTests(unittest.TestCase):
    def test_export_filters_extra_fields_and_does_not_copy_state(self):
        job = build_jobs([offer()], date(2026, 12, 7), 180)[0][0]
        with tempfile.TemporaryDirectory() as temporary:
            data, docs = Path(temporary)/'data', Path(temporary)/'docs'
            write_json(data/'jobs.json', [{**job, **SENTINELS}])
            write_json(data/'state.json', {'phase':'dry_run_complete', 'last_run':'2026-12-07T13:21:16Z', 'pending':SENTINELS})
            build(data, docs)
            exported = (docs/'jobs.json').read_text(encoding='utf-8')
            for value in SENTINELS.values():
                self.assertNotIn(value, exported)
            self.assertNotIn('pending', exported)
            self.assertEqual(len(json.loads(exported)['jobs']), 1)
            self.assertFalse((docs/'state.json').exists())

    def test_failed_scrape_or_wrong_company_prevents_export(self):
        job = build_jobs([offer()], date(2026, 12, 7), 180)[0][0]
        for phase, changes in [('failed', {}), ('dry_run_complete', {'cif':'other'}),
                               ('dry_run_complete', {'url':'javascript:alert(1)'})]:
            with self.subTest(phase=phase, changes=changes), tempfile.TemporaryDirectory() as temporary:
                data, docs = Path(temporary)/'data', Path(temporary)/'docs'
                write_json(data/'jobs.json', [{**job, **changes}])
                write_json(data/'state.json', {'phase':phase})
                with self.assertRaises(ScraperError):
                    build(data, docs)
                self.assertFalse((docs/'jobs.json').exists())

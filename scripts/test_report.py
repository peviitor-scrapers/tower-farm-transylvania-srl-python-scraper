"""Run the existing unittest suite and publish its actual results as HTML."""

import argparse
import io
import time
import unittest
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from src.config import ROOT

GROUPS = {
    "test_scraper": ("Scraper", "Validarea ofertelor, API, publicare și reluare simulată."),
    "test_privacy": ("Minimizarea datelor", "Excluderea descrierilor, contactelor și datelor personale din rezultat."),
    "test_maintenance": ("Mentenanță", "ANAF, cache, curățare, recuperarea firmei și verificarea șablonului."),
    "test_pages": ("Prezentare GitHub Pages", "Exportul datelor permise pentru pagina de prezentare."),
}
LABELS = {"passed": "Reușit", "failed": "Eșuat", "error": "Eroare", "skipped": "Omis",
          "expected_failure": "Eșec așteptat", "unexpected_success": "Reușită neașteptată"}
STYLE = """*{box-sizing:border-box}body{margin:0;padding:40px 20px;background:#fcf5ef;color:#292929;font:16px/1.5 system-ui,sans-serif}
main{max-width:980px;margin:auto;background:#fffdfb;border-radius:16px;padding:32px;box-shadow:0 6px 26px #442e1c0c}
h1{font-size:30px;margin:0 0 8px}p{margin:8px 0}.muted{color:#777}.summary{padding:14px 18px;background:#edf7ef;border-radius:8px;margin:22px 0;color:#23613b}
.problem{background:#fff0ed;color:#a52d23}.row{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:18px 14px;border-bottom:1px solid #efdfd3}
.row h2{font-size:17px;margin:0;color:#b94336}.row p{font-size:14px;margin:2px 0}.button{background:#bf4738;color:white!important;border-radius:9px;padding:7px 20px;text-decoration:none;font-size:14px;font-weight:600;white-space:nowrap}
a{color:#b94336;text-underline-offset:3px}a:hover{filter:brightness(.85)}.footer{margin-top:32px;display:flex;gap:24px;flex-wrap:wrap;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:14px;margin-top:24px}th,td{text-align:left;padding:12px 8px;border-bottom:1px solid #efdfd3;vertical-align:top}
td:first-child{overflow-wrap:anywhere}code{font-size:12px}.passed{color:#23613b}.failed,.error,.unexpected_success{color:#a52d23}.skipped,.expected_failure{color:#805b20}
@media(max-width:600px){body{padding:18px 10px}main{padding:22px 16px}.row{align-items:flex-start;flex-direction:column;gap:10px}h1{font-size:25px}}
"""


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = {}
        self.started = {}

    def startTest(self, test):
        super().startTest(test)
        self.started[test.id()] = time.perf_counter()
        self.records[test.id()] = {"name": test.id(), "status": "error", "seconds": 0}

    def stopTest(self, test):
        self.records[test.id()]["seconds"] = time.perf_counter() - self.started[test.id()]
        super().stopTest(test)

    def mark(self, test, status):
        # Class-level setup failures/skips may arrive without startTest.
        self.records.setdefault(test.id(), {"name": test.id(), "seconds": 0})["status"] = status

    def addSuccess(self, test):
        self.mark(test, "passed")
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.mark(test, "failed")
        super().addFailure(test, err)

    def addError(self, test, err):
        self.mark(test, "error")
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.mark(test, "skipped")
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.mark(test, "expected_failure")
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.mark(test, "unexpected_success")
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.records[test.id()]["status"] = "failed" if issubclass(err[0], test.failureException) else "error"
        super().addSubTest(test, subtest, err)


def summary(records):
    passed = sum(row["status"] == "passed" for row in records)
    failed = sum(row["status"] in ("failed", "error", "unexpected_success") for row in records)
    skipped = sum(row["status"] == "skipped" for row in records)
    return f"{len(records)} teste · {passed} reușite · {failed} probleme · {skipped} omise", failed


def page(title, content, timestamp, back):
    return f'''<!doctype html>
<html lang="ro"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} — TOWER FARM TRANSYLVANIA SRL</title><style>{STYLE}</style></head>
<body><main><h1>{escape(title)}</h1>
<p class="muted">Rezultatele testelor automate pentru scraperul TOWER FARM TRANSYLVANIA SRL.</p>
<p class="muted">Rulare: {escape(timestamp)} · Teste offline, cu servicii simulate.</p>
{content}
<nav class="footer"><a href="{back}">← Înapoi</a><a href="offline-tests.txt">Raport text complet</a>
<a href="https://github.com/peviitor-scrapers/tower-farm-transylvania-srl-python-scraper/actions/workflows/tests.yml">Rulări GitHub Actions</a></nav>
</main></body></html>'''


def write_reports(result, output_dir, log):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    records = list(result.records.values())
    grouped = defaultdict(list)
    for row in records:
        grouped[row["name"].split(".")[0]].append(row)
    total, problems = summary(records)
    content = f'<div class="summary{" problem" if problems else ""}">{escape(total)}</div>'
    for module, rows in grouped.items():
        title, description = GROUPS.get(module, (module.replace("_", " "), "Teste automate."))
        # Discovery module names are Python identifiers; filenames stay local.
        filename = module.replace(".", "_") + ".html"
        totals, failures = summary(rows)
        content += f'''<section class="row"><div><h2>{escape(title)}</h2><p class="muted">{escape(description)}</p>
<p>{escape(totals)}</p></div><a class="button" href="{escape(filename)}">Vezi raport</a></section>'''
        table = f'<div class="summary{" problem" if failures else ""}">{escape(totals)}</div>'
        table += '<table><thead><tr><th scope="col">Test</th><th scope="col">Rezultat</th><th scope="col">Durată</th></tr></thead><tbody>'
        for row in rows:
            status = row["status"]
            table += f'<tr><td><code>{escape(row["name"])}</code></td><td class="{status}">{escape(LABELS[status])}</td><td>{row["seconds"]:.3f}s</td></tr>'
        table += '</tbody></table>'
        (output_dir / filename).write_text(page(title, table, stamp, "./"), encoding="utf-8")
    (output_dir / "offline-tests.txt").write_text(log, encoding="utf-8")
    (output_dir / "index.html").write_text(page("Rapoarte teste", content, stamp, "../"), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/test-results")
    args = parser.parse_args(argv)
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=RecordedResult).run(suite)
    write_reports(result, args.output_dir, stream.getvalue())
    print(stream.getvalue())
    print(f"HTML reports: {args.output_dir / 'index.html'}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

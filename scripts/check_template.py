"""Compare the reviewed Python reference subtree, not unrelated project versions."""

import argparse
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

from src.config import DATA_DIR, ROOT
from src.http_client import Client, ScraperError
from src.storage import write_json


def check(*, config_path=ROOT / "config/template.json", data_dir=DATA_DIR, client=None):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    repo = config["repository"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ScraperError("Invalid reference repository.")
    for field in ("reviewed_commit", "reviewed_tree"):
        if not re.fullmatch(r"[0-9a-f]{40}", config[field]):
            raise ScraperError("Invalid reviewed reference hash.")
    client = client or Client()
    branch = quote(config["branch"], safe="")
    tree = client.json("GET", f"https://api.github.com/repos/{repo}/git/trees/{branch}")
    matches = [item for item in tree.get("tree", []) if item.get("path") == config["path"] and item.get("type") == "tree"]
    if len(matches) != 1 or tree.get("truncated"):
        raise ScraperError("Reference subtree missing or GitHub tree incomplete.")
    latest = matches[0]["sha"]
    if not isinstance(latest, str) or not re.fullmatch(r"[0-9a-f]{40}", latest):
        raise ScraperError("GitHub returned an invalid reference subtree hash.")
    report = {"repository": repo, "path": config["path"], "reviewed_commit": config["reviewed_commit"],
              "reviewed_tree": config["reviewed_tree"], "latest_tree": latest,
              "updates_available": latest != config["reviewed_tree"],
              "review_url": f"https://github.com/{repo}/compare/{config['reviewed_commit']}...{branch}"}
    write_json(Path(data_dir) / "template-sync.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)
    try:
        report = check(data_dir=args.data_dir)
        print(json.dumps(report, indent=2))
        if report["updates_available"]:
            print("::warning::Python reference template changed; review the template-sync report.")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as stream:
                stream.write(f"Reference updates available: {report['updates_available']}\n\nReview: {report['review_url']}\n")
        return 0
    except (ScraperError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Template check failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

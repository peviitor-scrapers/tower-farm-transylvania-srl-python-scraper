import json
from pathlib import Path

from .http_client import ScraperError


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.state_path = self.directory / "state.json"
        self.audit_path = self.directory / "uploaded_urls.txt"
        try:
            self.state = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {}
            if not isinstance(self.state, dict):
                raise ValueError
            self.uploaded = set(self.audit_path.read_text(encoding="utf-8").splitlines()) if self.audit_path.exists() else set()
        except (OSError, ValueError):
            raise ScraperError("Cannot read state/audit files; preserve them and investigate before uploading.") from None

    def save(self):
        write_json(self.state_path, self.state)

    def record_uploaded(self, url):
        if url not in self.uploaded:
            self.directory.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as stream:
                stream.write(url + "\n")
            self.uploaded.add(url)

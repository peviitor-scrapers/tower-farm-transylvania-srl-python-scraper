import json
import time
import urllib.error
import urllib.request

from .config import ANOFM_API, REPOSITORY


class ScraperError(RuntimeError):
    """An actionable failure; no raw source response is logged."""


class HTTPFailure(ScraperError):
    def __init__(self, status, url, api_error=None):
        super().__init__(f"HTTP {status}: {url}")
        self.status = status
        self.api_error = api_error


class Client:
    def __init__(self, timeout=30, attempts=3):
        self.timeout = timeout
        self.attempts = attempts

    def json(self, method, url, body=None):
        # ANOFM's paginated POST is a read-only search, as in its public website.
        # Mutations in peviitor are never retried automatically.
        attempts = self.attempts if method == "GET" or url == ANOFM_API else 1
        for attempt in range(attempts):
            data = None if body is None else json.dumps(body).encode("utf-8")
            request = urllib.request.Request(
                url, data=data, method=method,
                headers={"User-Agent": REPOSITORY + "/1.0", "Accept": "application/json",
                         "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    # Read the complete JSON in memory, like the reference scraper.
                    # fetch_offers then selects allowed fields; never persist raw JSON.
                    result = json.load(response)
                if not isinstance(result, dict):
                    raise ScraperError(f"Expected a JSON object: {url}")
                return result
            except urllib.error.HTTPError as error:
                try:
                    detail = json.loads(error.read()).get("error")
                except (ValueError, AttributeError):
                    detail = None
                if error.code not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                    raise HTTPFailure(error.code, url, detail) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt + 1 == attempts:
                    raise ScraperError(f"Connection failed: {url}") from None
            except ValueError:
                raise ScraperError(f"Invalid JSON: {url}") from None
            time.sleep(2 ** attempt)
        raise ScraperError(f"Request failed: {url}")

    def check_url(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": REPOSITORY + "/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                if response.status != 200 or response.url.rstrip("/") != url.rstrip("/"):
                    raise ScraperError(f"Job page is unavailable or redirected: {url}")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ScraperError(f"Cannot confirm the ANOFM job page: {url}") from None

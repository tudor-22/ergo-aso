from __future__ import annotations

import json
import plistlib
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


SEARCH_URL = "https://itunes.apple.com/search"
LOOKUP_URL = "https://itunes.apple.com/lookup"
HINTS_URL = "https://search.itunes.apple.com/WebObjects/MZSearchHints.woa/wa/hints"

# Country codes accepted by Apple's public endpoints -> numeric App Store
# storefronts. The hints endpoint predates the country parameter and needs the
# storefront header; unknown countries still work with Search and Lookup.
STOREFRONTS: dict[str, int] = {
    "ae": 143481, "ar": 143505, "at": 143445, "au": 143460, "bd": 143490,
    "be": 143446, "bg": 143526, "bh": 143559, "bn": 143560, "br": 143503,
    "ca": 143455, "ch": 143459, "cl": 143483, "cn": 143465, "co": 143501,
    "cr": 143495, "cy": 143557, "cz": 143489, "de": 143443, "dk": 143458,
    "do": 143508, "dz": 143563, "ec": 143509, "ee": 143518, "eg": 143516,
    "es": 143454, "fi": 143447, "fr": 143442, "gb": 143444, "gh": 143573,
    "gr": 143448, "gt": 143504, "hk": 143463, "hn": 143510, "hr": 143494,
    "hu": 143482, "id": 143476, "ie": 143449, "il": 143491, "in": 143467,
    "iq": 143617, "is": 143558, "it": 143450, "jm": 143511, "jo": 143528,
    "jp": 143462, "ke": 143529, "kh": 143579, "kr": 143466, "kw": 143493,
    "kz": 143517, "lb": 143497, "lk": 143486, "lu": 143451, "lv": 143519,
    "ma": 143620, "mo": 143515, "mt": 143521, "mx": 143468, "my": 143473,
    "ng": 143561, "ni": 143512, "nl": 143452, "no": 143457, "np": 143484,
    "nz": 143461, "om": 143562, "pa": 143485, "pe": 143507, "ph": 143474,
    "pk": 143477, "pl": 143478, "pt": 143453, "py": 143513, "qa": 143498,
    "ro": 143487, "rs": 143500, "ru": 143469, "sa": 143479, "se": 143456,
    "sg": 143464, "si": 143499, "sk": 143496, "sv": 143506, "th": 143475,
    "tr": 143480, "tw": 143470, "tz": 143572, "ua": 143492, "ug": 143537,
    "us": 143441, "uy": 143514, "ve": 143502, "vn": 143471, "za": 143472,
}


class AppleAPIError(RuntimeError):
    pass


def normalize_country(country: str) -> str:
    value = country.strip().lower()
    return "gb" if value == "uk" else value


@dataclass
class AppleResult:
    app_id: str
    name: str
    subtitle: str
    developer: str
    average_rating: float | None
    rating_count: int
    position: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "app_id": self.app_id,
            "trackName": self.name,
            "subtitle": self.subtitle,
            "sellerName": self.developer,
            "averageUserRating": self.average_rating,
            "userRatingCount": self.rating_count,
            "position": self.position,
        }


class AppleClient:
    def __init__(
        self,
        *,
        timeout: float = 15.0,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self.retries = retries
        self.sleep = sleep
        self._cache: dict[str, Any] = {}

    def _request(self, url: str, *, headers: dict[str, str] | None = None, binary: bool = False) -> Any:
        cache_key = url + json.dumps(headers or {}, sort_keys=True)
        if cache_key in self._cache:
            return self._cache[cache_key]
        request_headers = {
            "Accept": "application/json, application/xml;q=0.9, */*;q=0.8",
            "User-Agent": "ErgoASO/2.0 (local ASO research; https://github.com/tudor-22/ergo-aso)",
            **(headers or {}),
        }
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                request = urllib.request.Request(url, headers=request_headers)
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read()
                    value = payload if binary else json.loads(payload.decode("utf-8"))
                    self._cache[cache_key] = value
                    return value
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in {429, 500, 502, 503, 504} or attempt == self.retries:
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == self.retries:
                    break
            self.sleep(0.6 * (2**attempt))
        raise AppleAPIError(f"Apple request failed for {url}: {last_error}") from last_error

    def hints(self, term: str, country: str) -> list[str]:
        country = normalize_country(country)
        storefront = STOREFRONTS.get(country)
        if storefront is None:
            raise AppleAPIError(
                f"autocomplete is not mapped for storefront '{country}'; use search/import or add its storefront ID"
            )
        query = urllib.parse.urlencode({"clientApplication": "Software", "term": term})
        payload = self._request(
            f"{HINTS_URL}?{query}",
            headers={
                "X-Apple-Store-Front": f"{storefront},29",
                "User-Agent": "AppStore/1.0 (iPhone; iOS 18.0)",
            },
            binary=True,
        )
        try:
            parsed = plistlib.loads(payload)
        except Exception as exc:
            raise AppleAPIError(f"Apple returned invalid autocomplete data for '{term}': {exc}") from exc
        hints: list[str] = []
        for item in parsed.get("hints", []):
            value = item.get("term") if isinstance(item, dict) else None
            if isinstance(value, str) and value.strip():
                hints.append(" ".join(value.split()))
        return hints

    def search(self, term: str, country: str, *, limit: int = 25) -> tuple[int, list[AppleResult]]:
        country = normalize_country(country)
        query = urllib.parse.urlencode(
            {
                "term": term,
                "entity": "software",
                "country": country,
                "limit": max(1, min(200, limit)),
            }
        )
        data = self._request(f"{SEARCH_URL}?{query}")
        results: list[AppleResult] = []
        for index, item in enumerate(data.get("results", []), start=1):
            results.append(
                AppleResult(
                    app_id=str(item.get("trackId", "")),
                    name=str(item.get("trackName") or ""),
                    subtitle=str(item.get("subtitle") or ""),
                    developer=str(item.get("sellerName") or ""),
                    average_rating=_optional_float(item.get("averageUserRating")),
                    rating_count=_int(item.get("userRatingCount")),
                    position=index,
                )
            )
        return int(data.get("resultCount") or len(results)), results

    def lookup(self, app_ids: list[str], country: str) -> list[AppleResult]:
        if not app_ids:
            return []
        country = normalize_country(country)
        query = urllib.parse.urlencode(
            {"id": ",".join(app_ids), "country": country}
        )
        data = self._request(f"{LOOKUP_URL}?{query}")
        results: list[AppleResult] = []
        for item in data.get("results", []):
            results.append(
                AppleResult(
                    app_id=str(item.get("trackId", "")),
                    name=str(item.get("trackName") or ""),
                    subtitle=str(item.get("subtitle") or ""),
                    developer=str(item.get("sellerName") or ""),
                    average_rating=_optional_float(item.get("averageUserRating")),
                    rating_count=_int(item.get("userRatingCount")),
                    position=0,
                )
            )
        return results


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _optional_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


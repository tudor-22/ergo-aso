from __future__ import annotations

import base64
import json
import os
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


OAUTH_URL = "https://appleid.apple.com/auth/oauth2/token"
API_BASE = "https://api.ads.apple.com/v1"
DEFAULT_CONFIG_PATH = Path("~/.ergo-aso/config.json").expanduser()
APP_STORE_GENRES = {
    "BUSINESS",
    "EDUCATION",
    "ENTERTAINMENT",
    "FINANCE",
    "FOOD_DRINK",
    "GAMES",
    "HEALTH_FITNESS",
    "LIFESTYLE",
    "NEW_PUBLICATION",
    "PHOTO_VIDEO",
    "PRODUCTIVITY_UTILITIES",
    "SHOPPING",
    "SOCIAL_NETWORKING",
    "SPORTS",
    "TRAVEL",
}


class AppleAdsError(RuntimeError):
    pass


class AppleAdsConfigError(AppleAdsError):
    pass


class AppleAdsHTTPError(AppleAdsError):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        self.api_message = message
        super().__init__(f"Apple Ads API returned HTTP {status}: {message}")


def default_insight_range(period: str, *, today: date | None = None) -> tuple[str, str, str]:
    """Return start, end, and API granularity for the latest complete period."""
    current = today or date.today()
    if period == "week":
        days_since_saturday = (current.weekday() - 5) % 7
        if days_since_saturday == 0:
            days_since_saturday = 7
        end = current - timedelta(days=days_since_saturday)
        start = end - timedelta(days=6)
        return start.isoformat(), end.isoformat(), "WEEKLY_SUN_SAT"
    if period == "month":
        previous = current.replace(day=1) - timedelta(days=1)
        start = previous.replace(day=1)
        return start.isoformat(), previous.isoformat(), "MONTHLY"
    raise ValueError("period must be 'week' or 'month'")


@dataclass
class AppleAdsConfig:
    client_id: str
    team_id: str
    key_id: str
    private_key_path: Path
    ad_account_id: str | None = None


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _der_integer(data: bytes, offset: int) -> tuple[bytes, int]:
    if offset >= len(data) or data[offset] != 0x02:
        raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
    offset += 1
    if offset >= len(data):
        raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
    length = data[offset]
    offset += 1
    if length & 0x80:
        count = length & 0x7F
        if count == 0 or offset + count > len(data):
            raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
        length = int.from_bytes(data[offset : offset + count], "big")
        offset += count
    value = data[offset : offset + length]
    if len(value) != length or not value:
        raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
    return value.lstrip(b"\x00"), offset + length


def der_signature_to_jose(der: bytes) -> bytes:
    """Convert OpenSSL's DER ECDSA signature into JOSE's fixed r||s bytes."""
    if len(der) < 6 or der[0] != 0x30:
        raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
    offset = 1
    compact = length = der[offset]
    offset += 1
    if compact & 0x80:
        count = compact & 0x7F
        if count == 0 or count > 2 or offset + count > len(der):
            raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
        length = int.from_bytes(der[offset : offset + count], "big")
        offset += count
    if offset + length != len(der):
        raise AppleAdsError("OpenSSL returned an invalid ECDSA signature")
    r, offset = _der_integer(der, offset)
    s, offset = _der_integer(der, offset)
    if offset != len(der) or len(r) > 32 or len(s) > 32:
        raise AppleAdsError("OpenSSL returned an invalid P-256 ECDSA signature")
    return r.rjust(32, b"\x00") + s.rjust(32, b"\x00")


def create_client_secret(
    config: AppleAdsConfig,
    *,
    issued_at: int | None = None,
    lifetime: int = 3600,
) -> str:
    """Create an ES256 client secret without persisting it or printing key data."""
    if not 1 <= lifetime < 180 * 86400:
        raise ValueError("Apple Ads client-secret lifetime must be below 180 days")
    if not config.private_key_path.is_file():
        raise AppleAdsConfigError(f"Apple Ads private key not found at {config.private_key_path}")
    try:
        mode = stat.S_IMODE(config.private_key_path.stat().st_mode)
    except OSError:
        mode = 0
    if mode & 0o077:
        raise AppleAdsConfigError(
            f"Apple Ads private key permissions are too open ({mode:o}); run: "
            f"chmod 600 {config.private_key_path}"
        )
    issued_at = int(time.time()) if issued_at is None else int(issued_at)
    header = {"alg": "ES256", "kid": config.key_id}
    payload = {
        "iss": config.team_id,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "aud": "https://appleid.apple.com",
        "sub": config.client_id,
    }
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    try:
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(config.private_key_path)],
            input=signing_input.encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AppleAdsError(f"could not run OpenSSL to sign the Apple Ads client secret: {exc}") from exc
    if result.returncode != 0:
        raise AppleAdsError("OpenSSL could not sign the Apple Ads client secret; check the private key")
    return f"{signing_input}.{_b64url(der_signature_to_jose(result.stdout))}"


def _config_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AppleAdsConfigError(f"could not read Ergo config at {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise AppleAdsConfigError(f"Ergo config at {path} must be a JSON object")
    return value


def save_apple_ads_config(
    values: dict[str, Any],
    *,
    path: Path = DEFAULT_CONFIG_PATH,
) -> Path:
    target = Path(path).expanduser().resolve()
    raw = _config_file(target)
    current = raw.get("apple_ads")
    if current is None:
        current = {}
    if not isinstance(current, dict):
        raise AppleAdsConfigError("apple_ads in Ergo config must be an object")
    merged = dict(current)
    for key, value in values.items():
        if value is not None and str(value).strip():
            merged[key] = str(value).strip()
    raw["apple_ads"] = merged
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.parent.chmod(0o700)
    except OSError:
        pass
    temporary = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    os.replace(temporary, target)
    return target


def load_apple_ads_config(
    *,
    path: Path = DEFAULT_CONFIG_PATH,
    environ: dict[str, str] | None = None,
) -> AppleAdsConfig:
    env = os.environ if environ is None else environ
    raw = _config_file(Path(path).expanduser())
    values = raw.get("apple_ads") or {}
    if not isinstance(values, dict):
        raise AppleAdsConfigError("apple_ads in Ergo config must be an object")
    client_id = env.get("APPLE_ADS_CLIENT_ID") or values.get("client_id")
    team_id = env.get("APPLE_ADS_TEAM_ID") or values.get("team_id")
    key_id = env.get("APPLE_ADS_KEY_ID") or values.get("key_id")
    private_key = env.get("APPLE_ADS_PRIVATE_KEY_PATH") or values.get("private_key_path")
    ad_account_id = env.get("APPLE_ADS_AD_ACCOUNT_ID") or values.get("ad_account_id")
    missing = [
        name
        for name, value in (
            ("client_id", client_id),
            ("team_id", team_id),
            ("key_id", key_id),
            ("private_key_path", private_key),
        )
        if not value
    ]
    if missing:
        raise AppleAdsConfigError(
            "Apple Ads configuration is incomplete (missing "
            + ", ".join(missing)
            + "); run `ergo-aso ads configure` or set APPLE_ADS_* environment variables"
        )
    if ad_account_id and not str(ad_account_id).strip().isdigit():
        raise AppleAdsConfigError("apple_ads.ad_account_id must be Apple's numeric ad account ID")
    key_path = Path(str(private_key)).expanduser().resolve()
    return AppleAdsConfig(
        client_id=str(client_id).strip(),
        team_id=str(team_id).strip(),
        key_id=str(key_id).strip(),
        private_key_path=key_path,
        ad_account_id=str(ad_account_id).strip() if ad_account_id else None,
    )


def generate_keypair(directory: str | Path, *, force: bool = False) -> tuple[Path, Path, str]:
    root = Path(directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    private_path = root / "apple-ads-private-key.pem"
    public_path = root / "apple-ads-public-key.pem"
    if not force and (private_path.exists() or public_path.exists()):
        raise FileExistsError(
            f"Apple Ads key files already exist in {root}; pass --force only if you intend to replace them"
        )
    try:
        generated = subprocess.run(
            [
                "openssl", "ecparam", "-genkey", "-name", "prime256v1",
                "-noout", "-out", str(private_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=15,
        )
        if generated.returncode != 0:
            raise AppleAdsError("OpenSSL could not generate a P-256 private key")
        extracted = subprocess.run(
            ["openssl", "ec", "-in", str(private_path), "-pubout", "-out", str(public_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AppleAdsError(f"could not run OpenSSL to generate the Apple Ads key pair: {exc}") from exc
    if extracted.returncode != 0:
        raise AppleAdsError("OpenSSL could not extract the Apple Ads public key")
    try:
        private_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        public_path.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
    except OSError:
        pass
    return private_path, public_path, public_path.read_text(encoding="utf-8")


class AppleAdsClient:
    def __init__(
        self,
        config: AppleAdsConfig,
        *,
        timeout: float = 20.0,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.timeout = timeout
        self.retries = retries
        self.sleep = sleep
        self.clock = clock
        self._access_token: str | None = None
        self._token_expires_at = 0.0

    def _send_json(self, request: urllib.request.Request, *, retry_auth: bool = True) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read()
                    return json.loads(payload.decode("utf-8")) if payload else {}
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                message = body
                try:
                    parsed = json.loads(body)
                    error = parsed.get("error", parsed) if isinstance(parsed, dict) else parsed
                    if isinstance(error, dict):
                        message = str(error.get("message") or error.get("detail") or error)
                    else:
                        message = str(error)
                except json.JSONDecodeError:
                    message = body[:500] or exc.reason
                http_error = AppleAdsHTTPError(exc.code, " ".join(message.split())[:500])
                if retry_auth and exc.code == 401:
                    raise http_error
                last_error = http_error
                if exc.code not in {429, 500, 502, 503, 504} or attempt == self.retries:
                    raise http_error from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == self.retries:
                    break
            self.sleep(0.6 * (2**attempt))
        raise AppleAdsError(f"Apple Ads request failed: {last_error}") from last_error

    def access_token(self) -> str:
        now = self.clock()
        if self._access_token and now < self._token_expires_at - 60:
            return self._access_token
        secret = create_client_secret(self.config, issued_at=int(now))
        body = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self.config.client_id,
                "client_secret": secret,
                "scope": "searchadsorg",
            }
        ).encode("ascii")
        request = urllib.request.Request(
            OAUTH_URL,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": "ErgoASO/2.0",
            },
            method="POST",
        )
        response = self._send_json(request)
        token = response.get("access_token") if isinstance(response, dict) else None
        if not token:
            raise AppleAdsError("Apple did not return an access token for the Apple Ads credentials")
        expires_in = int(response.get("expires_in") or 3600)
        self._access_token = str(token)
        self._token_expires_at = now + expires_in
        return self._access_token

    def _api(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        context: bool = True,
    ) -> dict[str, Any]:
        url = f"{API_BASE}{path}"
        for auth_attempt in range(2):
            token = self.access_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "ErgoASO/2.0",
            }
            if context:
                if not self.config.ad_account_id:
                    raise AppleAdsConfigError(
                        "apple_ads.ad_account_id is required; run `ergo-aso ads accounts` "
                        "then configure the account ID you want to use"
                    )
                headers["X-AP-Context"] = f"adAccountId={self.config.ad_account_id}"
            data = None
            if payload is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            request = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                return self._send_json(request)
            except AppleAdsHTTPError as exc:
                if exc.status == 401 and auth_attempt == 0:
                    self._access_token = None
                    self._token_expires_at = 0
                    continue
                raise
        raise AppleAdsError("Apple Ads authentication failed after token refresh")

    def accounts(self) -> list[dict[str, Any]]:
        response = self._api("GET", "/acls", context=False)
        result = response.get("result") if isinstance(response, dict) else None
        acls = result.get("acls") if isinstance(result, dict) else None
        return acls if isinstance(acls, list) else []

    def me(self) -> dict[str, Any]:
        response = self._api("GET", "/me", context=False)
        return response.get("result") if isinstance(response.get("result"), dict) else {}

    def keyword_suggestions(
        self,
        app_id: str,
        *,
        country: str | None = None,
        terms: list[str] | None = None,
        page_size: int = 100,
        max_results: int = 200,
    ) -> list[dict[str, Any]]:
        filters: list[dict[str, Any]] = [
            {"field": "promotedObjectId", "operator": "EQUALS", "value": [str(app_id)]},
            {"field": "promotedObjectType", "operator": "EQUALS", "value": ["APPSTORE_APP"]},
        ]
        if terms:
            filters.append({"field": "terms", "operator": "IN", "value": terms})
        if country:
            filters.append(
                {"field": "countriesOrRegions", "operator": "IN", "value": [country.upper()]}
            )
        page_size = max(1, min(200, int(page_size)))
        max_results = max(1, min(2000, int(max_results)))
        output: list[dict[str, Any]] = []
        offset = 0
        while len(output) < max_results:
            payload = {
                "filters": filters,
                "sorting": [{"field": "popularity", "order": "DESC"}],
                "pagination": {"offset": offset, "pageSize": page_size},
            }
            response = self._api("POST", "/suggestions/keywords/query", payload)
            rows = response.get("result") if isinstance(response, dict) else None
            if not isinstance(rows, list):
                raise AppleAdsError("Apple Ads keyword suggestions response did not contain a result list")
            for row in rows:
                text = str(row.get("text") or "").strip()
                popularity = row.get("popularity")
                if text and isinstance(popularity, (int, float)):
                    output.append(
                        {
                            "keyword": text,
                            "popularity": max(0.0, min(100.0, float(popularity))),
                            "source": "apple-ads-keyword-suggestions",
                        }
                    )
            if len(rows) < page_size:
                break
            offset += len(rows)
        return output[:max_results]

    def phrase_popularity(
        self,
        phrases: list[str],
        *,
        chunk_size: int = 50,
    ) -> list[dict[str, Any]]:
        clean = list(dict.fromkeys(" ".join(str(value).split()) for value in phrases if str(value).strip()))
        output: list[dict[str, Any]] = []
        size = max(1, min(100, chunk_size))
        for index in range(0, len(clean), size):
            chunk = clean[index : index + size]
            payload = {
                "filters": [
                    {"field": "queryType", "operator": "EQUALS", "value": ["SEARCH"]},
                    {"field": "phrase", "operator": "IN", "value": chunk},
                ]
            }
            response = self._api("POST", "/suggestions/phrases/query", payload)
            rows = response.get("result") if isinstance(response, dict) else None
            if not isinstance(rows, list):
                raise AppleAdsError("Apple Ads phrase response did not contain a result list")
            for row in rows:
                phrase = str(row.get("phrase") or "").strip()
                popularity = row.get("popularity")
                if phrase and isinstance(popularity, (int, float)):
                    output.append(
                        {
                            "keyword": phrase,
                            "popularity": max(0.0, min(100.0, float(popularity))),
                            "source": "apple-ads-phrase-popularity",
                        }
                    )
        return output

    def search_term_popularity(
        self,
        *,
        country: str,
        genre: str,
        start: str,
        end: str,
        granularity: str = "MONTHLY",
        page_size: int = 5000,
        max_results: int = 5000,
    ) -> list[dict[str, Any]]:
        country_code = country.strip().upper()
        genre_code = genre.strip().upper()
        if genre_code not in APP_STORE_GENRES:
            raise ValueError(f"unsupported App Store genre '{genre}'; use one of {', '.join(sorted(APP_STORE_GENRES))}")
        if granularity not in {"MONTHLY", "WEEKLY_SUN_SAT"}:
            raise ValueError("granularity must be MONTHLY or WEEKLY_SUN_SAT")
        try:
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
        except ValueError as exc:
            raise ValueError("search-term popularity dates must use YYYY-MM-DD") from exc
        if end_date < start_date:
            raise ValueError("search-term popularity end date is before its start date")
        page_size = max(1, min(5000, int(page_size)))
        max_results = max(1, min(20000, int(max_results)))
        output: list[dict[str, Any]] = []
        offset = 0
        while len(output) < max_results:
            payload = {
                "fields": [
                    "rankInGenre",
                    "searchPopularityInGenre",
                    "searchPopularity1to100",
                    "searchPopularity1to5",
                ],
                "filters": [
                    {"field": "countryOrRegion", "operator": "EQUALS", "value": country_code},
                    {"field": "genre", "operator": "EQUALS", "value": genre_code},
                ],
                "sorting": [{"field": "rankInGenre", "order": "ASC"}],
                "timeRange": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat(),
                    "granularity": granularity,
                },
                "pagination": {"offset": offset, "pageSize": page_size},
            }
            response = self._api("POST", "/insights/apps/search-term-popularity/query", payload)
            result = response.get("result") if isinstance(response, dict) else None
            rows = result.get("rows") if isinstance(result, dict) else None
            if not isinstance(rows, list):
                raise AppleAdsError("Apple Ads search-term popularity response did not contain result.rows")
            for row in rows:
                term = str(row.get("searchTerm") or "").strip()
                popularity = row.get("searchPopularity1to100")
                if not term or not isinstance(popularity, (int, float)):
                    continue
                period_value = row.get("week") or row.get("month")
                output.append(
                    {
                        "keyword": term,
                        "popularity": max(0.0, min(100.0, float(popularity))),
                        "rank_in_genre": row.get("rankInGenre"),
                        "popularity_in_genre": row.get("searchPopularityInGenre"),
                        "popularity_1to5": row.get("searchPopularity1to5"),
                        "period": period_value,
                        "country": str(row.get("countryOrRegion") or country_code),
                        "genre": str(row.get("genre") or genre_code),
                        "source": "apple-ads-insights",
                    }
                )
                if len(output) >= max_results:
                    break
            if len(rows) < page_size:
                break
            offset += len(rows)
        return output


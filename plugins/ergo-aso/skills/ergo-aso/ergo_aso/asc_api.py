from __future__ import annotations

import json
import os
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .apple_ads import AppleAdsError, _b64url, der_signature_to_jose


API_BASE = "https://api.appstoreconnect.apple.com"
ALLOWED_HOSTS = {"api.appstoreconnect.apple.com"}
DEFAULT_CONFIG_PATH = Path("~/.ergo-aso/config.json").expanduser()


class AscError(RuntimeError):
    pass


class AscConfigError(AscError):
    pass


class AscHTTPError(AscError):
    def __init__(self, status: int, message: str, payload: Any = None) -> None:
        self.status = status
        self.api_message = message
        self.payload = payload
        super().__init__(f"App Store Connect API returned HTTP {status}: {message}")


@dataclass
class AscConfig:
    key_id: str
    issuer_id: str
    private_key_path: Path
    private_key: str = field(repr=False, default="")


def load_asc_config(
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    environ: dict[str, str] | None = None,
) -> AscConfig:
    env = os.environ if environ is None else environ
    raw: dict[str, Any] = {}
    path = Path(config_path).expanduser()
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AscConfigError(f"could not read Ergo config at {path}: {exc}") from exc
        if isinstance(loaded, dict):
            raw = loaded.get("asc") or {}
        if not isinstance(raw, dict):
            raise AscConfigError("asc in Ergo config must be an object")
    key_id = env.get("ASC_KEY_ID") or raw.get("key_id")
    issuer_id = env.get("ASC_ISSUER_ID") or raw.get("issuer_id")
    key_path = env.get("ASC_P8") or raw.get("p8_path") or "~/.ergo-aso/AuthKey.p8"
    missing = [name for name, value in (("key_id", key_id), ("issuer_id", issuer_id)) if not value]
    if missing:
        raise AscConfigError(
            "App Store Connect configuration is incomplete (missing "
            + ", ".join(missing)
            + "); set ASC_KEY_ID/ASC_ISSUER_ID or configure ~/.ergo-aso/config.json"
        )
    private_path = Path(str(key_path)).expanduser().resolve()
    if not private_path.is_file():
        raise AscConfigError(f"App Store Connect private key not found at {private_path}")
    try:
        mode = stat.S_IMODE(private_path.stat().st_mode)
    except OSError:
        mode = 0
    if mode & 0o077:
        raise AscConfigError(
            f"App Store Connect private key permissions are too open ({mode:o}); "
            f"run: chmod 600 {private_path}"
        )
    return AscConfig(
        key_id=str(key_id).strip(),
        issuer_id=str(issuer_id).strip(),
        private_key_path=private_path,
    )


def create_asc_jwt(
    config: AscConfig,
    *,
    now: int | None = None,
    lifetime: int = 1200,
) -> str:
    if not 60 <= lifetime <= 1200:
        raise AscConfigError("App Store Connect JWT lifetime must be between 60 and 1200 seconds")
    if not config.private_key_path.is_file():
        raise AscConfigError(f"App Store Connect private key not found at {config.private_key_path}")
    try:
        mode = stat.S_IMODE(config.private_key_path.stat().st_mode)
    except OSError:
        mode = 0
    if mode & 0o077:
        raise AscConfigError(
            f"App Store Connect private key permissions are too open ({mode:o}); "
            f"run: chmod 600 {config.private_key_path}"
        )
    timestamp = int(time.time()) if now is None else int(now)
    header = {"alg": "ES256", "kid": config.key_id, "typ": "JWT"}
    payload = {
        "iss": config.issuer_id,
        "iat": timestamp,
        "exp": timestamp + lifetime,
        "aud": "appstoreconnect-v1",
    }
    unsigned = (
        _b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode())
    )
    try:
        process = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(config.private_key_path)],
            input=unsigned.encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AscConfigError(f"could not run OpenSSL to sign the App Store Connect JWT: {exc}") from exc
    if process.returncode != 0:
        raise AscConfigError("OpenSSL could not sign the App Store Connect JWT; check the private key")
    try:
        signature = der_signature_to_jose(process.stdout)
    except AppleAdsError as exc:
        raise AscConfigError(str(exc)) from exc
    return f"{unsigned}.{_b64url(signature)}"


def validate_api_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/v") or "://" in path or ".." in path:
        raise AscError("API path must be a relative App Store Connect path such as /v1/apps")
    parsed = urllib.parse.urlsplit(path)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith(("/v1/", "/v2/", "/v3/")):
        raise AscError("API path must start with /v1/, /v2/, or /v3/")
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def _validated_next_url(current: str, next_url: str) -> str:
    absolute = urllib.parse.urljoin(current, next_url)
    parsed = urllib.parse.urlsplit(absolute)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise AscError(f"refusing pagination link to untrusted host: {parsed.hostname}")
    return absolute


class AscClient:
    def __init__(
        self,
        config: AscConfig,
        *,
        timeout: float = 30.0,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.timeout = timeout
        self.retries = retries
        self.sleep = sleep
        self.clock = clock
        self._token = ""
        self._token_key = ""

    def _request_json(
        self,
        request: urllib.request.Request,
        *,
        retry_server: bool,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read()
                    if not payload:
                        return {}
                    parsed = json.loads(payload.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        raise AscError("App Store Connect returned a non-object JSON response")
                    return parsed
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                parsed: Any = None
                message = body[:1000]
                try:
                    parsed = json.loads(body)
                    errors = parsed.get("errors") if isinstance(parsed, dict) else None
                    if isinstance(errors, list) and errors:
                        message = "; ".join(
                            str(error.get("detail") or error.get("title") or error)
                            for error in errors
                            if isinstance(error, dict)
                        )
                except json.JSONDecodeError:
                    pass
                error = AscHTTPError(exc.code, " ".join(message.split())[:1000], parsed)
                last_error = error
                retryable = exc.code == 429 or (retry_server and exc.code in {500, 502, 503, 504})
                if not retryable or attempt == self.retries:
                    raise error from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == self.retries:
                    break
            self.sleep(0.8 * (2**attempt))
        raise AscError(f"App Store Connect request failed: {last_error}") from last_error

    def _auth_token(self) -> str:
        current = int(self.clock())
        bucket = current // 600
        cache_key = f"{self.config.key_id}:{self.config.issuer_id}:{bucket}"
        if self._token and self._token_key == cache_key:
            return self._token
        self._token = create_asc_jwt(self.config, now=current, lifetime=1200)
        self._token_key = cache_key
        return self._token

    def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        absolute_url: str | None = None,
    ) -> dict[str, Any]:
        method = method.upper()
        if method not in {"GET", "POST", "PATCH", "PUT", "DELETE"}:
            raise AscError(f"unsupported HTTP method: {method}")
        if absolute_url:
            parsed = urllib.parse.urlsplit(absolute_url)
            if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
                raise AscError("absolute requests are allowed only to api.appstoreconnect.apple.com")
            url = absolute_url
        else:
            url = API_BASE + validate_api_path(path)
        headers = {
            "Authorization": f"Bearer {self._auth_token()}",
            "Accept": "application/json",
            "User-Agent": "ErgoASO/asc",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        return self._request_json(request, retry_server=method == "GET")

    def get_all(self, path: str, *, max_pages: int = 1000) -> dict[str, Any]:
        validated_path = validate_api_path(path)
        initial_url = API_BASE + validated_path
        url = initial_url
        rows: list[Any] = []
        first: dict[str, Any] | None = None
        pages = 0
        while url:
            page = (
                self.request("GET", path)
                if url == initial_url
                else self.request("GET", path, absolute_url=url)
            )
            if first is None:
                first = page
            rows.extend(page.get("data") or [])
            pages += 1
            if pages > max_pages:
                raise AscError(f"pagination exceeded {max_pages} pages")
            next_url = (page.get("links") or {}).get("next")
            if not next_url:
                break
            if pages >= max_pages:
                raise AscError(f"pagination exceeded {max_pages} pages")
            url = _validated_next_url(url, str(next_url))
        result = dict(first or {})
        result["data"] = rows
        return result


def mutation_summary(method: str, path: str, body: Any) -> dict[str, Any]:
    summary: dict[str, Any] = {"method": method.upper(), "path": validate_api_path(path)}
    if isinstance(body, dict):
        summary["body_keys"] = sorted(str(key) for key in body)
        data = body.get("data")
        if isinstance(data, dict):
            summary["data_type"] = data.get("type")
            summary["data_id"] = data.get("id")
    return summary


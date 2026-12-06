"""Small JSON HTTP helper shared by cloud provider adapters."""
import http.client
import json
import urllib.error
import urllib.request


# Statuses meaning the provider turned the request away without running it.
RETRYABLE_STATUSES = {429, 503, 529}
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_ERROR_BYTES = 2000


class ProviderHTTPError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _read_limited(response, limit: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            size = int(declared)
        except (TypeError, ValueError) as exc:
            raise ProviderHTTPError("Provider returned an invalid Content-Length.") from exc
        if size < 0 or size > limit:
            raise ProviderHTTPError("Provider response exceeds the configured size limit.")
    data = response.read(limit + 1)
    if len(data) > limit:
        raise ProviderHTTPError("Provider response exceeds the configured size limit.")
    return data


def post_json(url: str, headers: dict[str, str], payload: dict, timeout: int) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = _read_limited(response, MAX_RESPONSE_BYTES).decode("utf-8")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ProviderHTTPError("Provider returned a non-object JSON response.")
        return result
    except urllib.error.HTTPError as exc:
        detail = exc.read(MAX_ERROR_BYTES).decode("utf-8", errors="replace")
        raise ProviderHTTPError(
            f"HTTP {exc.code}: {detail}",
            retryable=exc.code in RETRYABLE_STATUSES,
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ProviderHTTPError(str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise ProviderHTTPError("Provider returned invalid JSON.") from exc

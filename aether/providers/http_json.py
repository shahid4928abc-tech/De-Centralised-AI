"""Small JSON HTTP helper shared by cloud provider adapters."""
import http.client
import json
import urllib.error
import urllib.request


# Statuses meaning the provider turned the request away without running it.
RETRYABLE_STATUSES = {429, 503, 529}


class ProviderHTTPError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def post_json(url: str, headers: dict[str, str], payload: dict, timeout: int) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read().decode("utf-8")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ProviderHTTPError("Provider returned a non-object JSON response.")
        return result
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        raise ProviderHTTPError(
            f"HTTP {exc.code}: {detail}",
            retryable=exc.code in RETRYABLE_STATUSES,
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ProviderHTTPError(str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise ProviderHTTPError("Provider returned invalid JSON.") from exc

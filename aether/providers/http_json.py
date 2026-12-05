"""Small JSON HTTP helper shared by cloud provider adapters."""
import json
import urllib.error
import urllib.request


class ProviderHTTPError(RuntimeError):
    pass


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
        raise ProviderHTTPError(f"HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ProviderHTTPError(str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise ProviderHTTPError("Provider returned invalid JSON.") from exc

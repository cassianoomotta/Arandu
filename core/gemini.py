import re

import httpx


GEMINI_MODELS = ("gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-flash-lite-latest")
GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiConfigurationError(RuntimeError):
    """A Gemini request failed because of a shared credential or access setting."""


def require_gemini_success(response: httpx.Response) -> None:
    if response.is_success:
        return

    labels = []
    try:
        error = response.json().get("error", {})
        labels = [error.get("status")]
        labels.extend(item.get("reason") for item in error.get("details", []))
        if "user location is not supported" in error.get("message", "").lower():
            labels.append("LOCATION_UNSUPPORTED")
    except (AttributeError, TypeError, ValueError):
        pass

    # Google can echo request data. Only log machine-readable error codes.
    codes = [label for label in labels if isinstance(label, str) and re.fullmatch(r"[A-Z][A-Z_0-9]{1,79}", label)]
    description = f"Gemini HTTP {response.status_code}"
    if codes:
        description += f" ({', '.join(codes)})"
    if response.status_code == 401 or any(
        code.startswith("API_KEY_") or code in {"LOCATION_UNSUPPORTED", "SERVICE_DISABLED"}
        for code in codes
    ):
        raise GeminiConfigurationError(description)
    raise httpx.HTTPStatusError(description, request=response.request, response=response)


def check_gemini_generation() -> None:
    """Check the current environment's Gemini credential without running ingestion."""
    from database.config import settings

    if not settings.GEMINI_API_KEY:
        raise GeminiConfigurationError("GEMINI_API_KEY is not configured.")

    last_error = None
    with httpx.Client(headers={"x-goog-api-key": settings.GEMINI_API_KEY}, timeout=20.0) as client:
        for model in GEMINI_MODELS:
            try:
                response = client.post(
                    f"{GEMINI_MODELS_URL}/{model}:generateContent",
                    json={
                        "contents": [{"parts": [{"text": "Reply with OK."}]}],
                        "generationConfig": {"maxOutputTokens": 128},
                    },
                )
                require_gemini_success(response)
                print(f"Gemini generation accepted using {model}.")
                return
            except httpx.HTTPError as error:
                print(f"{model}: {error}")
                last_error = error
    raise RuntimeError("Gemini generation failed with all configured models.") from last_error


if __name__ == "__main__":
    check_gemini_generation()

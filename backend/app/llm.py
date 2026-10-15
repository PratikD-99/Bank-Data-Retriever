"""
Thin wrapper around an OpenAI-compatible chat API.

Groq and a local Ollama server both speak this format, so switching provider
is a settings change (see .env.example), not a code change.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
import openai

BACKEND_DIR = Path(__file__).resolve().parent.parent

PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "default_model": "openai/gpt-oss-120b",
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "key_env": None,                  # local server needs no real key
        "default_model": "qwen3:8b",
    },
}


class LLMError(RuntimeError):
    """A problem calling the LLM, with a message that is safe to show the user."""


class LLMClient:
    def __init__(self, provider: str, model: str, api_key: str, base_url: str):
        self.provider = provider
        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def complete(self, messages: list) -> str:
        """Send the conversation and return the model's reply text (a JSON string)."""
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                response_format={"type": "json_object"},
            )
        except openai.AuthenticationError as exc:
            raise LLMError("The API key was rejected. Check GROQ_API_KEY in backend/.env.") from exc
        except openai.RateLimitError as exc:
            raise LLMError("Rate limit reached. Wait a moment and try again.") from exc
        except openai.NotFoundError as exc:
            raise LLMError(
                f"Model '{self.model}' was not found on {self.provider}. "
                "Set LLM_MODEL in backend/.env to a model listed at https://console.groq.com/docs/models."
            ) from exc
        except openai.APIConnectionError as exc:
            raise LLMError(f"Could not reach {self.provider}. Check your internet connection.") from exc
        except openai.APIStatusError as exc:
            raise LLMError(f"{self.provider} returned an error ({exc.status_code}): {exc.message}") from exc
        return response.choices[0].message.content or ""


def make_llm_from_env(load_env: bool = True) -> LLMClient:
    """Build the client from environment variables (and backend/.env)."""
    if load_env:
        load_dotenv(BACKEND_DIR / ".env")

    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    if provider not in PROVIDERS:
        raise LLMError(f"Unknown LLM_PROVIDER '{provider}'. Use one of: {', '.join(PROVIDERS)}.")
    cfg = PROVIDERS[provider]

    api_key = "not-needed"
    if cfg["key_env"]:
        api_key = os.getenv(cfg["key_env"], "").strip()
        if not api_key:
            raise LLMError(
                f"{cfg['key_env']} is missing. Copy backend/.env.example to backend/.env and add your key."
            )

    model = os.getenv("LLM_MODEL", "").strip() or cfg["default_model"]
    base_url = os.getenv("LLM_BASE_URL", "").strip() or cfg["base_url"]
    return LLMClient(provider, model, api_key, base_url)

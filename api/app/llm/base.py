"""Interface commune aux fournisseurs de LLM."""

import time
from dataclasses import dataclass
from typing import Protocol

import httpx

MAX_ATTEMPTS = 4
MAX_WAIT_SECONDS = 20.0
RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Le fournisseur n'a pas pu répondre."""


class LLMConfigurationError(LLMError):
    """Clé API absente ou refusée, ou compte sans accès à l'API."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


def _wait_seconds(response: httpx.Response, attempt: int) -> float:
    """Respecte le délai demandé par le fournisseur, dans une limite raisonnable."""
    try:
        wait = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        wait = 1.5 * attempt
    return min(max(wait, 0), MAX_WAIT_SECONDS)


class LLMProvider(Protocol):
    def generate(self, system: str, user: str) -> LLMResult: ...


class ChatCompletionsProvider:
    """Groq, Mistral et OpenAI partagent le même format d'appel « chat completions »."""

    name: str
    url: str

    def __init__(
        self,
        api_key: str,
        model: str,
        temperature: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigurationError(
                f"Clé API {self.name} absente : renseignez-la dans le fichier .env."
            )
        self._model = model
        self._temperature = temperature
        self._client = httpx.Client(
            headers={"Authorization": f"Bearer {api_key}"}, timeout=60, transport=transport
        )

    def generate(self, system: str, user: str) -> LLMResult:
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        response = self._post(payload)
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMError(f"Réponse inattendue de {self.name}.") from error
        if not isinstance(text, str) or not text.strip():
            raise LLMError(f"{self.name} a renvoyé une réponse vide.")
        return LLMResult(
            text=text.strip(),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )

    def _post(self, payload: dict) -> httpx.Response:
        """Réessaie en cas de limite de débit ou de panne passagère."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._client.post(self.url, json=payload)
            except httpx.HTTPError as error:
                raise LLMError(f"{self.name} est injoignable.") from error
            if response.status_code not in RETRY_STATUS or attempt == MAX_ATTEMPTS:
                break
            time.sleep(_wait_seconds(response, attempt))

        if response.status_code in (401, 403):
            raise LLMConfigurationError(f"Clé API {self.name} refusée : vérifiez le fichier .env.")
        if response.status_code == 402:
            raise LLMConfigurationError(
                f"Le compte {self.name} n'a pas accès à l'API : abonnement ou crédits requis."
            )
        if response.status_code == 429:
            raise LLMError(f"Limite d'utilisation de {self.name} atteinte, réessayez plus tard.")
        if response.is_error:
            raise LLMError(f"{self.name} a renvoyé une erreur {response.status_code}.")
        return response

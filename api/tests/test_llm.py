"""Fournisseurs de LLM : appels, nouveaux essais et messages d'erreur, avec un faux serveur."""

import json

import httpx
import pytest

from app.llm import LLMConfigurationError, LLMError
from app.llm.base import LLMResult
from app.llm.groq import GroqProvider
from app.llm.mistral import MistralProvider
from app.llm.openai import OpenAIProvider

SUCCESS = {
    "choices": [{"message": {"content": " Bonjour "}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 3},
}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("app.llm.base.time.sleep", lambda _: None)


def provider(handler, cls=MistralProvider):
    return cls("cle-de-test", "modele", 0.1, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    ("cls", "host"),
    [
        (GroqProvider, "api.groq.com"),
        (MistralProvider, "api.mistral.ai"),
        (OpenAIProvider, "api.openai.com"),
    ],
)
def test_appel_reussi(cls, host):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    assert provider(handler, cls).generate("sys", "user") == LLMResult("Bonjour", 12, 3)
    assert requests[0].url.host == host
    assert requests[0].headers["authorization"] == "Bearer cle-de-test"
    assert json.loads(requests[0].content)["temperature"] == 0.1


def test_nouvel_essai_apres_limite_de_debit():
    responses = iter([httpx.Response(429), httpx.Response(200, json=SUCCESS)])
    assert provider(lambda _: next(responses)).generate("s", "u").text == "Bonjour"


def test_respecte_le_delai_demande(monkeypatch):
    waits = []
    monkeypatch.setattr("app.llm.base.time.sleep", waits.append)
    responses = iter(
        [
            httpx.Response(429, headers={"retry-after": "7"}),
            httpx.Response(429, headers={"retry-after": "3600"}),
            httpx.Response(200, json=SUCCESS),
        ]
    )
    provider(lambda _: next(responses)).generate("s", "u")
    assert waits == [7, 20]


def test_compte_sans_abonnement():
    with pytest.raises(LLMConfigurationError, match="abonnement"):
        provider(lambda _: httpx.Response(402)).generate("s", "u")


def test_limite_persistante():
    with pytest.raises(LLMError, match="Limite"):
        provider(lambda _: httpx.Response(429)).generate("s", "u")


def test_cle_refusee():
    with pytest.raises(LLMConfigurationError, match="refusée"):
        provider(lambda _: httpx.Response(401)).generate("s", "u")


def test_cle_absente():
    with pytest.raises(LLMConfigurationError, match="absente"):
        MistralProvider("", "modele", 0.1)


def test_reponse_inattendue():
    with pytest.raises(LLMError, match="inattendue"):
        provider(lambda _: httpx.Response(200, json={})).generate("s", "u")

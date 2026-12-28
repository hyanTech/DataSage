"""Téléchargement du flux, avec un faux serveur : aucun accès à Internet."""

import httpx
import pytest

from app.etl.extract import ExtractError, fetch


def run_fetch(*responses: httpx.Response | Exception):
    """Sert les réponses dans l'ordre ; renvoie le résultat et le nombre d'appels."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        response = responses[len(calls)]
        calls.append(request)
        if isinstance(response, Exception):
            raise response
        return response

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        try:
            result = fetch("https://exemple.fr", {}, ("id", "cp"), client, retry_delay=0)
        except ExtractError as error:
            result = error
    return result, len(calls)


OK = {"json": [{"id": 1, "cp": "78000"}]}


def test_flux_valide():
    raw, calls = run_fetch(httpx.Response(200, **OK))
    assert raw.to_dict("records") == [{"id": 1, "cp": "78000"}]
    assert calls == 1


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.ConnectError("coupure")])
def test_nouvel_essai_apres_une_panne_passagere(failure):
    raw, calls = run_fetch(failure, httpx.Response(200, **OK))
    assert len(raw) == 1
    assert calls == 2


def test_abandon_apres_trois_echecs():
    error, calls = run_fetch(*[httpx.Response(503)] * 3)
    assert isinstance(error, ExtractError)
    assert calls == 3


def test_pas_de_nouvel_essai_apres_une_erreur_404():
    error, calls = run_fetch(httpx.Response(404))
    assert isinstance(error, ExtractError)
    assert calls == 1


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>"), "JSON"),
        (httpx.Response(200, json=[]), "vide"),
        (httpx.Response(200, json={"error": "x"}), "liste"),
        (httpx.Response(200, json=[{"id": 1}]), "cp"),
    ],
)
def test_reponse_inattendue(response, message):
    error, _ = run_fetch(response)
    assert isinstance(error, ExtractError)
    assert message in str(error)

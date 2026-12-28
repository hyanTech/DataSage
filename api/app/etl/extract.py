"""Téléchargement d'un flux public au format JSON."""

import logging
import time

import httpx
import pandas as pd

logger = logging.getLogger(__name__)

ATTEMPTS = 3


class ExtractError(Exception):
    """Le flux est inaccessible ou n'a pas la forme attendue."""


def fetch(
    url: str,
    params: dict[str, str],
    columns: tuple[str, ...],
    client: httpx.Client | None = None,
    retry_delay: float = 2,
) -> pd.DataFrame:
    """Télécharge le flux et vérifie que toutes les colonnes attendues sont là."""
    if client is None:
        with httpx.Client(timeout=60, follow_redirects=True) as new_client:
            return fetch(url, params, columns, new_client, retry_delay)

    try:
        rows = _get_with_retry(client, url, params, retry_delay).json()
    except ValueError as error:
        raise ExtractError("La réponse n'est pas du JSON valide") from error
    if not isinstance(rows, list) or not rows:
        raise ExtractError("Le flux est vide ou n'est pas une liste")

    raw = pd.DataFrame(rows)
    if missing := set(columns) - set(raw.columns):
        raise ExtractError(f"Colonnes absentes du flux : {', '.join(sorted(missing))}")
    return raw


def _get_with_retry(
    client: httpx.Client, url: str, params: dict[str, str], retry_delay: float
) -> httpx.Response:
    """Réessaie après une coupure ou une erreur du serveur (5xx), pas après une erreur 4xx."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            client_error = (
                isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500
            )
            if client_error or attempt == ATTEMPTS:
                raise ExtractError(f"Téléchargement impossible : {error}") from error
            logger.warning("Tentative %d/%d échouée : %s", attempt, ATTEMPTS, error)
            time.sleep(retry_delay * attempt)
    raise AssertionError("inaccessible")

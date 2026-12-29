"""Lance un import complet : python -m app.etl.run"""

import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import Connection, Engine, insert

from app.db import get_engine
from app.etl.load import ImportInProgressError
from app.etl.quality import QualityReport
from app.etl.sources import SOURCES, Source
from app.models import EtlRun

logger = logging.getLogger(__name__)


def run_import(source: Source, engine: Engine) -> QualityReport:
    """Importe une source et enregistre le résultat, réussi ou non, dans etl_runs."""
    started_at = datetime.now(UTC)
    report = QualityReport()
    run = {"source": source.name, "started_at": started_at}
    try:
        raw = source.extract()
        # Les données et leur rapport sont validés ensemble, ou pas du tout.
        with engine.begin() as conn:
            source.import_data(conn, raw, datetime.now(UTC), report)
            _record(conn, run, "success", report)
    except ImportInProgressError:
        raise  # pas un échec : l'autre import fera le travail
    except Exception as error:
        _record_failure(engine, run, report, error)
        raise
    return report


def _record(
    conn: Connection, run: dict, status: str, report: QualityReport, error: str | None = None
) -> None:
    values = {"status": status, "report": report.to_dict(), "error": error}
    conn.execute(insert(EtlRun).values(**run, **values, finished_at=datetime.now(UTC)))


def _record_failure(engine: Engine, run: dict, report: QualityReport, error: Exception) -> None:
    message = f"{type(error).__name__} : {error}"
    try:
        with engine.begin() as conn:
            _record(conn, run, "failed", report, message)
    except Exception:
        # La base est peut-être la cause de l'échec : ne pas masquer l'erreur d'origine.
        logger.exception("L'échec de l'import n'a pas pu être enregistré")


def import_all(engine: Engine) -> bool:
    """Importe toutes les sources. L'échec de l'une n'arrête pas les autres."""
    success = True
    for source in SOURCES.values():
        try:
            report = run_import(source, engine)
        except Exception:
            logger.exception("Import « %s » échoué", source.name)
            success = False
        else:
            logger.info("Import « %s » réussi\n%s", source.name, report)
    return success


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Ces bibliothèques décrivent chaque requête et chaque tâche : trop bavard ici.
    for name in ("httpx", "apscheduler"):
        logging.getLogger(name).setLevel(logging.WARNING)


if __name__ == "__main__":
    configure_logging()
    sys.exit(0 if import_all(get_engine()) else 1)

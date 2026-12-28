"""Imports planifiés : un au démarrage, puis à intervalle régulier (python scheduler.py)."""

import logging
import signal
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.config import get_settings
from app.db import get_engine
from app.etl.run import configure_logging, import_all

logger = logging.getLogger(__name__)


def build_scheduler(job: Callable[[], object], interval_minutes: int) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=UTC)
    scheduler.add_job(
        job,
        "interval",
        minutes=interval_minutes,
        next_run_time=datetime.now(UTC),  # premier import tout de suite
        max_instances=1,  # jamais deux imports planifiés en même temps
        # Après une mise en veille du PC : un seul import de rattrapage, même très en retard.
        coalesce=True,
        misfire_grace_time=None,
    )
    return scheduler


def main() -> None:
    configure_logging()
    # « docker compose stop » envoie SIGTERM : sortir proprement, après l'import en cours.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    interval = get_settings().etl_interval_minutes
    logger.info("Planification démarrée : un import toutes les %d minutes", interval)
    build_scheduler(lambda: import_all(get_engine()), interval).start()


if __name__ == "__main__":
    main()

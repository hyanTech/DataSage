"""Rapport de qualité d'un import."""

from collections import Counter
from dataclasses import asdict, dataclass, field


@dataclass
class QualityReport:
    stations_read: int = 0
    stations_loaded: int = 0
    prices_read: int = 0
    prices_loaded: int = 0
    history_added: int = 0
    # Lignes écartées, par motif
    rejected: Counter[str] = field(default_factory=Counter)
    # Lignes gardées malgré une information manquante ou invalide, par motif
    warnings: Counter[str] = field(default_factory=Counter)

    def reject(self, reason: str, count: int) -> None:
        if count:
            self.rejected[reason] += int(count)

    def warn(self, reason: str, count: int) -> None:
        if count:
            self.warnings[reason] += int(count)

    def to_dict(self) -> dict:
        """Version enregistrée en JSON dans la table etl_runs."""
        return asdict(self) | {"rejected": dict(self.rejected), "warnings": dict(self.warnings)}

    def __str__(self) -> str:
        lines = [
            f"Stations : {self.stations_read} lues, {self.stations_loaded} chargées",
            f"Prix     : {self.prices_read} lus, {self.prices_loaded} chargés",
            f"Historique : {self.history_added} prix ajoutés",
            f"Rejets   : {self.rejected.total()}",
            *(f"  - {reason} : {count}" for reason, count in self.rejected.most_common()),
            f"Alertes  : {self.warnings.total()}",
            *(f"  - {reason} : {count}" for reason, count in self.warnings.most_common()),
        ]
        return "\n".join(lines)

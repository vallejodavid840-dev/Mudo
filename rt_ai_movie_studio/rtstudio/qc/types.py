from __future__ import annotations
from dataclasses import dataclass, field, asdict

SEV = {"info": 0, "minor": 1, "major": 2, "critical": 3}


@dataclass
class Defect:
    level: str            # A..G
    code: str
    severity: str         # minor | major | critical
    message: str
    t_start: float | None = None
    t_end: float | None = None
    cause: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class QCReport:
    target: str
    defects: list[Defect] = field(default_factory=list)
    # nivel -> "pass" | "fail" | "skipped: motivo" | "error: ..."  (los 'skipped' NO cuentan como aprobados)
    levels: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)

    @property
    def approved(self) -> bool:
        return not any(SEV[d.severity] >= SEV["major"] for d in self.defects) and \
            not any(v.startswith("error") for v in self.levels.values())

    def to_dict(self):
        return {"target": self.target, "approved": self.approved, "levels": self.levels,
                "metrics": self.metrics, "defects": [d.to_dict() for d in self.defects]}

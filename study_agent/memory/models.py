from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import uuid4


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class StudyRecord:
    content: str
    summary: str
    problems: list[str]
    tomorrow_suggestions: list[str]
    created_at: str = field(default_factory=now_iso)
    id: str = field(default_factory=lambda: str(uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudyMemoRecord:
    courses: list[str]
    learned_content: str = ""
    completed_tasks: str = ""
    unfinished_tasks: str = ""
    strong_points: str = ""
    weak_points: str = ""
    blockers: str = ""
    tomorrow_focus: str = ""
    tomorrow_priority: str = ""
    study_hours: float = 0.0
    study_status: str = "一般"
    date: str = field(default_factory=lambda: date.today().isoformat())
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    id: str = field(default_factory=lambda: str(uuid4()))
    record_type: str = "daily_memo"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PlanRecord:
    course: str
    exam_date: str
    plan: dict[str, Any]
    created_at: str = field(default_factory=now_iso)
    id: str = field(default_factory=lambda: str(uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

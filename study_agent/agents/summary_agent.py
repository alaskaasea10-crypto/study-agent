from __future__ import annotations

import re
from datetime import date
from typing import Any

from study_agent.agents.base import BaseAgent
from study_agent.memory.models import StudyMemoRecord, StudyRecord


class LearningSummaryAgent(BaseAgent):
    """Create and maintain structured daily learning memos."""

    STUDY_STATUSES = {"很顺利", "一般", "有些吃力", "状态较差"}

    def save_memo(
        self,
        payload: dict[str, Any],
        record_id: str | None = None,
    ) -> dict[str, Any]:
        record = self._normalize_memo(payload)
        saved = self.memory.save_learning_memo(record.to_dict(), record_id=record_id)
        return {
            "record": saved,
            "brief": self.build_brief(saved),
            "memory_update_hint": "学习备忘录已保存；薄弱点、卡点和明日重点会参与后续计划与提醒。",
        }

    def delete_memo(self, record_id: str) -> bool:
        return self.memory.delete_learning_memo(record_id)

    def build_brief(self, record: dict[str, Any]) -> dict[str, str]:
        completed = self._first_point(record.get("completed_tasks"))
        learned = self._first_point(record.get("learned_content"))
        blocker = self._first_point(record.get("blockers"))
        weak = self._first_point(record.get("weak_points"))
        priority = self._first_point(record.get("tomorrow_priority"))
        focus = self._first_point(record.get("tomorrow_focus"))
        return {
            "today_completed": completed or learned or "未记录具体完成内容",
            "today_blocker": blocker or weak or "未记录具体卡点",
            "tomorrow_focus": priority or focus or "未设置明日重点",
        }

    def summarize(self, content: str) -> dict[str, Any]:
        """Keep the legacy API callable while storing a minimal structured memo."""
        text = str(content or "").strip()
        if not text:
            return {
                "summary": "尚未填写今日学习内容。",
                "problem_analysis": [],
                "tomorrow_suggestions": [],
            }
        saved = self.memory.save_learning_memo(
            StudyMemoRecord(
                courses=[],
                learned_content=text,
                date=date.today().isoformat(),
            ).to_dict()
        )
        brief = self.build_brief(saved)
        return {
            "summary": brief["today_completed"],
            "problem_analysis": [brief["today_blocker"]] if brief["today_blocker"] != "未记录具体卡点" else [],
            "tomorrow_suggestions": [brief["tomorrow_focus"]] if brief["tomorrow_focus"] != "未设置明日重点" else [],
            "record": saved,
        }

    def _normalize_memo(self, payload: dict[str, Any]) -> StudyMemoRecord:
        courses = payload.get("courses", [])
        if isinstance(courses, str):
            courses = self._points(courses)
        courses = [str(item).strip() for item in courses if str(item).strip()] if isinstance(courses, list) else []
        status = str(payload.get("study_status") or "一般")
        if status not in self.STUDY_STATUSES:
            status = "一般"
        try:
            hours = max(0.0, min(float(payload.get("study_hours", 0.0)), 24.0))
        except (TypeError, ValueError):
            hours = 0.0
        record_date = str(payload.get("date") or date.today().isoformat())[:10]
        return StudyMemoRecord(
            date=record_date,
            courses=courses,
            learned_content=self._clean(payload.get("learned_content")),
            completed_tasks=self._clean(payload.get("completed_tasks")),
            unfinished_tasks=self._clean(payload.get("unfinished_tasks")),
            strong_points=self._clean(payload.get("strong_points")),
            weak_points=self._clean(payload.get("weak_points")),
            blockers=self._clean(payload.get("blockers")),
            tomorrow_focus=self._clean(payload.get("tomorrow_focus")),
            tomorrow_priority=self._clean(payload.get("tomorrow_priority")),
            study_hours=hours,
            study_status=status,
        )

    def _first_point(self, value: Any) -> str:
        points = self._points(value)
        if not points:
            return ""
        text = points[0]
        return text[:80] + ("..." if len(text) > 80 else "")

    @staticmethod
    def _points(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        text = str(value or "").strip()
        if not text:
            return []
        return [item.strip() for item in re.split(r"[\n,，、；;]+", text) if item.strip()]

    @staticmethod
    def _clean(value: Any) -> str:
        return str(value or "").strip()

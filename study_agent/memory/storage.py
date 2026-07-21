from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from study_agent.config import settings
from study_agent.memory.models import PlanRecord, StudyRecord


DEFAULT_MEMORY: dict[str, Any] = {
    "study_records": [],
    "learning_memos": [],
    "plans": [],
    "scheduler_events": [],
    "today_tasks": [],
    "action_states": [],
    "vocabulary_memory": [],
    "selected_textbook": None,
    "user_profile": None,
}


class JsonMemoryStore:
    """Persistent local memory for the Study Agent."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings.memory_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write(DEFAULT_MEMORY)

    def load(self) -> dict[str, Any]:
        try:
            with self.path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (json.JSONDecodeError, FileNotFoundError):
            data = DEFAULT_MEMORY.copy()

        for key, value in DEFAULT_MEMORY.items():
            data.setdefault(key, [] if isinstance(value, list) else value)
        return data

    def _write(self, data: dict[str, Any]) -> None:
        with self.path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

    def save_study_record(self, record: StudyRecord) -> None:
        data = self.load()
        data["study_records"].append(record.to_dict())
        self._write(data)

    def save_learning_memo(
        self,
        record: dict[str, Any],
        record_id: str | None = None,
    ) -> dict[str, Any]:
        data = self.load()
        memos = data["learning_memos"]
        now = datetime.now().isoformat(timespec="seconds")
        memo = dict(record)
        memo["date"] = str(memo.get("date") or date.today().isoformat())[:10]
        memo["courses"] = [
            str(item).strip()
            for item in memo.get("courses", [])
            if str(item).strip()
        ] if isinstance(memo.get("courses"), list) else []
        memo["study_hours"] = self._safe_hours(memo.get("study_hours"))
        memo["study_status"] = str(memo.get("study_status") or "一般")
        memo["record_type"] = "daily_memo"

        existing = next(
            (
                item for item in memos
                if str(item.get("id")) == str(record_id)
                or (not record_id and str(item.get("date")) == memo["date"])
            ),
            None,
        )
        if existing:
            memo["id"] = existing.get("id") or record_id or str(uuid4())
            memo["created_at"] = existing.get("created_at") or now
            memo["updated_at"] = now
            existing.clear()
            existing.update(memo)
            saved = existing
        else:
            memo["id"] = str(record_id or memo.get("id") or uuid4())
            memo["created_at"] = str(memo.get("created_at") or now)
            memo["updated_at"] = now
            memos.append(memo)
            saved = memo
        memos.sort(key=lambda item: (str(item.get("date", "")), str(item.get("updated_at", ""))))
        self._write(data)
        return dict(saved)

    def delete_learning_memo(self, record_id: str) -> bool:
        data = self.load()
        before = len(data["learning_memos"])
        data["learning_memos"] = [
            item for item in data["learning_memos"]
            if str(item.get("id")) != str(record_id)
        ]
        if len(data["learning_memos"]) == before:
            return False
        self._write(data)
        return True

    def learning_memos(
        self,
        days: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        memos = list(self.load().get("learning_memos", []))
        if days is not None:
            cutoff = date.today() - timedelta(days=max(int(days) - 1, 0))
            memos = [item for item in memos if self._parse_date(item.get("date")) >= cutoff]
        memos.sort(key=lambda item: (str(item.get("date", "")), str(item.get("updated_at", ""))), reverse=True)
        return memos[:limit] if limit is not None else memos

    def latest_learning_memo(self, target: date | None = None) -> dict[str, Any] | None:
        memos = self.learning_memos()
        if target is not None:
            target_text = target.isoformat()
            return next((item for item in memos if str(item.get("date")) == target_text), None)
        return memos[0] if memos else None

    def memo_risks(self) -> dict[str, Any]:
        memos = self.learning_memos(days=14)
        poor_status_streak = 0
        previous_date: date | None = None
        for memo in memos:
            memo_date = self._parse_date(memo.get("date"))
            if previous_date is not None and (previous_date - memo_date).days != 1:
                break
            if str(memo.get("study_status")) not in {"有些吃力", "状态较差"}:
                break
            poor_status_streak += 1
            previous_date = memo_date

        unfinished_streaks: dict[str, int] = {}
        if memos:
            latest_points = self._split_points(memos[0].get("unfinished_tasks"))
            for point in latest_points:
                streak = 0
                previous_date = None
                for memo in memos:
                    memo_date = self._parse_date(memo.get("date"))
                    if previous_date is not None and (previous_date - memo_date).days != 1:
                        break
                    if point not in self._split_points(memo.get("unfinished_tasks")):
                        break
                    streak += 1
                    previous_date = memo_date
                if streak >= 2:
                    unfinished_streaks[point] = streak
        tomorrow_todos: list[str] = []
        if memos:
            for field in ("tomorrow_priority", "tomorrow_focus"):
                for point in self._split_points(memos[0].get(field)):
                    if point not in tomorrow_todos:
                        tomorrow_todos.append(point)
        return {
            "poor_status_streak": poor_status_streak,
            "repeated_unfinished_tasks": [
                {"task": task, "days": count}
                for task, count in sorted(unfinished_streaks.items(), key=lambda item: item[1], reverse=True)
            ],
            "recent_blockers": self._split_points(memos[0].get("blockers")) if memos else [],
            "tomorrow_todos": tomorrow_todos,
        }

    def save_plan(self, record: PlanRecord) -> None:
        data = self.load()
        data["plans"].append(record.to_dict())
        self._write(data)

    def update_latest_plan(self, plan: dict[str, Any]) -> bool:
        """Persist user edits to the latest matching generated plan."""
        data = self.load()
        course = str(plan.get("course") or "")
        exam_date = str(plan.get("exam_date") or "")[:10]
        target = next(
            (
                item
                for item in reversed(data["plans"])
                if str(item.get("course") or "") == course
                and str(item.get("exam_date") or "")[:10] == exam_date
            ),
            None,
        )
        if target is None:
            return False
        target["plan"] = dict(plan)
        target["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self._write(data)
        return True

    def save_scheduler_event(self, event: dict[str, Any]) -> bool:
        data = self.load()
        item = dict(event)
        event_key = str(item.get("event_key") or "").strip()
        existing = next(
            (
                saved
                for saved in data["scheduler_events"]
                if event_key and str(saved.get("event_key") or "") == event_key
            ),
            None,
        )
        if existing is not None:
            event_id = existing.get("id")
            created_at = existing.get("created_at")
            existing.update(item)
            existing["id"] = event_id or item.get("id")
            existing["created_at"] = created_at or item.get("created_at")
            self._write(data)
            return False
        data["scheduler_events"].append(item)
        self._write(data)
        return True

    def save_action_state(self, state: dict[str, Any]) -> dict[str, Any]:
        """Persist the current action transition for one plan day."""
        data = self.load()
        states = data["action_states"]
        item = dict(state)
        item["date"] = str(item.get("date") or date.today().isoformat())[:10]
        item["course"] = str(item.get("course") or "当前课程")
        item["plan_id"] = str(item.get("plan_id") or "")
        item["current_index"] = max(int(item.get("current_index", 0) or 0), 0)
        item.setdefault("mode", "normal")
        item.setdefault("action_status", "pending")
        item.setdefault("feedback_history", [])
        item.setdefault("processed_feedback_keys", [])
        item["updated_at"] = datetime.now().isoformat(timespec="seconds")

        existing = next(
            (
                saved
                for saved in states
                if str(saved.get("date")) == item["date"]
                and str(saved.get("course")) == item["course"]
                and str(saved.get("plan_id") or "") == item["plan_id"]
            ),
            None,
        )
        if existing is not None:
            created_at = existing.get("created_at")
            existing.clear()
            existing.update(item)
            existing["created_at"] = created_at or item["updated_at"]
            saved = existing
        else:
            item["id"] = str(item.get("id") or uuid4())
            item["created_at"] = item["updated_at"]
            states.append(item)
            saved = item
        self._write(data)
        return dict(saved)

    def today_action_state(
        self,
        target: date | None = None,
        course: str | None = None,
        plan_id: str | None = None,
    ) -> dict[str, Any] | None:
        day = (target or date.today()).isoformat()
        for item in reversed(self.load().get("action_states", [])):
            if str(item.get("date")) != day:
                continue
            if course and not self._same_course(course, item.get("course")):
                continue
            if plan_id is not None and str(item.get("plan_id") or "") != str(plan_id):
                continue
            return dict(item)
        return None

    def save_today_task(self, task: dict[str, Any]) -> None:
        data = self.load()
        item = dict(task)
        item.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
        item.setdefault("date", date.today().isoformat())
        data["today_tasks"].append(item)
        self._write(data)

    def today_tasks(self, target: date | None = None) -> list[dict[str, Any]]:
        day = (target or date.today()).isoformat()
        return [
            item for item in self.load().get("today_tasks", [])
            if str(item.get("date", "")) == day
        ]

    def add_vocabulary(self, vocabulary: dict[str, Any]) -> dict[str, Any] | None:
        from study_agent.dictionary.vocabulary_service import calculate_next_review

        word = str(vocabulary.get("word") or "").strip().lower()
        if not word:
            return None
        data = self.load()
        now = datetime.now().isoformat(timespec="seconds")
        definitions = vocabulary.get("definitions", []) if isinstance(vocabulary.get("definitions"), list) else []
        translations = vocabulary.get("translations", []) if isinstance(vocabulary.get("translations"), list) else []
        meaning_summary = "；".join(str(item) for item in translations[:2] if str(item).strip())
        if not meaning_summary:
            meaning_summary = "；".join(
                str(item.get("definition")) for item in definitions[:2]
                if isinstance(item, dict) and item.get("definition")
            )
        parts = vocabulary.get("parts_of_speech", []) if isinstance(vocabulary.get("parts_of_speech"), list) else []
        existing = next((item for item in data["vocabulary_memory"] if str(item.get("word", "")).lower() == word), None)
        if existing:
            existing.update({
                "last_seen_at": now,
                "phonetic": vocabulary.get("phonetic") or existing.get("phonetic", ""),
                "meaning_summary": meaning_summary or existing.get("meaning_summary", ""),
                "part_of_speech": " / ".join(str(item) for item in parts) or existing.get("part_of_speech", ""),
                "source": vocabulary.get("source") or existing.get("source", "DictionaryAPI.dev"),
            })
            record = existing
        else:
            schedule = calculate_next_review(1, "还不熟")
            record = {
                "word": word,
                "subject": "大学英语",
                "meaning_summary": meaning_summary,
                "phonetic": str(vocabulary.get("phonetic") or ""),
                "part_of_speech": " / ".join(str(item) for item in parts),
                "source": str(vocabulary.get("source") or "DictionaryAPI.dev"),
                "first_seen_at": now,
                "last_seen_at": now,
                "last_reviewed_at": "",
                "review_count": 0,
                "mastery_level": 1,
                "next_review_at": schedule["next_review_at"],
                "status": "learning",
            }
            data["vocabulary_memory"].append(record)
        self._write(data)
        return dict(record)

    def vocabulary_items(self) -> list[dict[str, Any]]:
        return list(reversed(self.load().get("vocabulary_memory", [])))

    def due_vocabulary(self, now: datetime | None = None) -> list[dict[str, Any]]:
        current = now or datetime.now()
        return [
            item for item in self.load().get("vocabulary_memory", [])
            if item.get("status") != "mastered" and self._parse_datetime(item.get("next_review_at")) <= current
        ]

    def review_vocabulary(self, word: str, feedback: str) -> dict[str, Any] | None:
        from study_agent.dictionary.vocabulary_service import calculate_next_review

        data = self.load()
        target = next((item for item in data["vocabulary_memory"] if str(item.get("word", "")).lower() == str(word).lower()), None)
        if not target:
            return None
        now = datetime.now().isoformat(timespec="seconds")
        schedule = calculate_next_review(int(target.get("mastery_level", 1)), feedback)
        target.update(schedule)
        target["last_reviewed_at"] = now
        target["review_count"] = int(target.get("review_count", 0)) + 1
        target["status"] = "mastered" if feedback == "已掌握" and int(target["mastery_level"]) >= 5 else "learning"
        self._write(data)
        return dict(target)

    def remove_vocabulary(self, word: str) -> bool:
        data = self.load()
        before = len(data["vocabulary_memory"])
        data["vocabulary_memory"] = [item for item in data["vocabulary_memory"] if str(item.get("word", "")).lower() != str(word).lower()]
        if len(data["vocabulary_memory"]) == before:
            return False
        self._write(data)
        return True

    def save_vocabulary_plan_task(self, vocabulary: dict[str, Any], task: str) -> None:
        word = str(vocabulary.get("word") or "").strip().lower()
        if not word:
            return
        data = self.load()
        today = date.today().isoformat()
        existing = next((item for item in data["today_tasks"] if item.get("source") == "个人生词本" and item.get("date") == today), None)
        if existing:
            words = list(dict.fromkeys([*existing.get("words", []), word]))
            existing["words"] = words
            existing["task"] = f"复习今日生词：{'、'.join(words)}，每词朗读例句并完成一次造句，预计 {max(8, len(words) * 2)} 分钟。"
        else:
            data["today_tasks"].append({
                "date": today,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "course": "大学英语",
                "problem_type": "unknown_vocabulary",
                "knowledge_point": word,
                "words": [word],
                "task": task,
                "source": "个人生词本",
            })
        self._write(data)

    def save_selected_textbook(self, textbook: dict[str, Any]) -> None:
        data = self.load()
        data["selected_textbook"] = textbook
        self._write(data)

    def selected_textbook(self) -> dict[str, Any] | None:
        textbook = self.load().get("selected_textbook")
        return textbook if isinstance(textbook, dict) else None

    def save_user_profile(self, profile: dict[str, Any]) -> None:
        data = self.load()
        data["user_profile"] = profile
        self._write(data)

    def user_profile(self) -> dict[str, Any] | None:
        profile = self.load().get("user_profile")
        return profile if isinstance(profile, dict) else None

    def reset_learning_memory(self) -> dict[str, int]:
        """Clear learned history while keeping onboarding and textbook choices."""
        data = self.load()
        reset_keys = (
            "study_records",
            "learning_memos",
            "plans",
            "scheduler_events",
            "today_tasks",
            "action_states",
            "vocabulary_memory",
        )
        cleared: dict[str, int] = {}
        for key in reset_keys:
            value = data.get(key, [])
            cleared[key] = len(value) if isinstance(value, list) else 0
            data[key] = []
        self._write(data)
        return cleared

    def recent_context(self, limit: int = 5) -> dict[str, Any]:
        data = self.load()
        study_records = data["study_records"][-limit:]
        learning_memos = self.learning_memos(limit=limit)
        plans = data["plans"][-limit:]
        return {
            "recent_study_records": study_records,
            "recent_learning_memos": learning_memos,
            "latest_learning_memo": self.latest_learning_memo(),
            "yesterday_learning_memo": self.latest_learning_memo(date.today() - timedelta(days=1)),
            "memo_risks": self.memo_risks(),
            "recent_plans": plans,
            "today_tasks": self.today_tasks(),
            "today_action_state": self.today_action_state(),
            "due_vocabulary": self.due_vocabulary(),
            "weak_points": self.weak_points(top_k=5),
            "profile": self.learning_profile(),
            "selected_textbook": self.selected_textbook(),
            "textbook_profile": self.textbook_profile(),
            "user_profile": self.user_profile(),
        }

    def weak_points(self, top_k: int = 5) -> list[dict[str, Any]]:
        data = self.load()
        counter: Counter[str] = Counter()
        latest: dict[str, str] = {}
        sources: dict[str, set[str]] = {}

        for record in data["study_records"]:
            problems = record.get("problems", [])
            if isinstance(problems, str):
                problems = [problems]
            for problem in problems:
                point = str(problem).strip()
                if not self._valid_memory_point(point):
                    continue
                counter[point] += 1
                latest[point] = max(latest.get(point, ""), str(record.get("created_at", "")))
                sources.setdefault(point, set()).add("学习总结")

        for memo in data.get("learning_memos", []):
            for point in self._split_points(memo.get("weak_points")):
                if not self._valid_memory_point(point):
                    continue
                counter[point] += 1
                latest[point] = max(latest.get(point, ""), str(memo.get("date") or memo.get("updated_at", "")))
                sources.setdefault(point, set()).add("学习备忘录")

        return [
            {
                "knowledge_point": point,
                "count": count,
                "latest_at": latest.get(point, ""),
                "source": "、".join(sorted(sources.get(point, set()))),
                "suggested_action": self._weak_point_action(count),
            }
            for point, count in counter.most_common(top_k)
        ]

    def latest_active_plan(self) -> dict[str, Any] | None:
        plans = self.load()["plans"]
        if not plans:
            return None
        future_plans = [
            item
            for item in plans
            if self._parse_date(item.get("exam_date")) >= date.today()
        ]
        return (future_plans or plans)[-1]

    def has_study_record_today(self, target: date | None = None) -> bool:
        day = target or date.today()
        has_legacy_record = any(
            self._parse_datetime(item.get("created_at")).date() == day
            for item in self.load()["study_records"]
        )
        return has_legacy_record or self.latest_learning_memo(day) is not None

    def learning_profile(self) -> dict[str, Any]:
        data = self.load()
        active_plan = self.latest_active_plan()
        user_profile = self.user_profile() or {}
        weak_points = self.weak_points(top_k=5)
        current_course = self._current_course(data, active_plan, user_profile)
        days_to_exam = self._days_to_exam(active_plan, user_profile)
        daily_hours = self._daily_hours(active_plan, user_profile)
        has_today = self.has_study_record_today()
        memo_risks = self.memo_risks()
        recent_status = self._recent_learning_status(data["study_records"], has_today)
        latest_memo = self.latest_learning_memo()
        if latest_memo:
            recent_status = f"最近备忘录状态：{latest_memo.get('study_status', '一般')}"

        risk_score = 0
        if days_to_exam is not None and days_to_exam <= 7:
            risk_score += 2
        if weak_points and int(weak_points[0]["count"]) >= 2:
            risk_score += 1
        if not has_today:
            risk_score += 1
        if memo_risks["poor_status_streak"] >= 2:
            risk_score += 2
        if memo_risks["repeated_unfinished_tasks"]:
            risk_score += 1
        risk_level = "高" if risk_score >= 4 else "中" if risk_score >= 2 else "低"

        top_point = weak_points[0]["knowledge_point"] if weak_points else "尚未识别"
        if weak_points:
            judgment = f"当前应优先稳定“{top_point}”，并通过连续复盘和专项训练减少重复卡点。"
        else:
            judgment = "记忆样本还较少，建议持续记录学习备忘录，Agent 会逐步形成个性化判断。"

        return {
            "current_course": current_course,
            "top_weak_points": weak_points[:3],
            "primary_weak_point": top_point,
            "recent_learning_status": recent_status,
            "risk_level": risk_level,
            "agent_judgment": judgment,
            "days_to_exam": days_to_exam,
            "daily_hours": daily_hours,
            "has_study_record_today": has_today,
            "summary_count": len(data["study_records"]) + len(data.get("learning_memos", [])),
            "latest_learning_memo": latest_memo,
            "yesterday_learning_memo": self.latest_learning_memo(date.today() - timedelta(days=1)),
            "memo_risks": memo_risks,
            "today_action_state": self.today_action_state(course=current_course),
            "selected_textbook": self.selected_textbook(),
            "textbook_profile": self.textbook_profile(current_course),
            "user_profile": user_profile,
        }

    def textbook_profile(self, course: str | None = None) -> dict[str, Any]:
        from study_agent.textbook.textbook_agent import TextbookAgent

        data = self.load()
        active_plan = self.latest_active_plan()
        current_course = course or self._current_course(data, active_plan)
        agent = TextbookAgent(memory=self)
        selected = self.selected_textbook()
        textbook = (
            selected
            if selected and self._same_course(current_course, selected.get("course", ""))
            else agent.default_textbook(current_course)
        )
        chapters = [str(chapter) for chapter in textbook.get("chapters", [])]
        weak_chapters: list[str] = []
        for point in self.weak_points(top_k=5):
            chapter = agent.match_chapter(
                str(textbook.get("course", current_course)),
                str(point.get("knowledge_point", "")),
                textbook,
            )
            if chapter and chapter not in weak_chapters:
                weak_chapters.append(chapter)

        recommended = (weak_chapters or chapters)[:5]
        if weak_chapters:
            advice = f"未来 3 天优先围绕“{'、'.join(weak_chapters[:2])}”进行薄弱点复盘和限时训练。"
        else:
            advice = "先按教材前几个核心章节建立学习基线，持续记录备忘录后会自动识别薄弱章节。"

        return {
            "current_textbook": textbook,
            "textbook_name": textbook.get("textbook_name", "未选择教材"),
            "course": textbook.get("course", current_course),
            "linked_chapters": chapters[:8],
            "weak_chapters": weak_chapters[:5],
            "recommended_chapters": recommended,
            "agent_advice": advice,
        }

    def personalized_suggestions(self) -> list[str]:
        data = self.load()
        profile = self.learning_profile()
        weak_points = profile["top_weak_points"]
        suggestions: list[str] = []

        if weak_points:
            top = weak_points[0]
            days = 2 if int(top["count"]) >= 2 else 1
            suggestions.append(
                f"“{top['knowledge_point']}”累计出现 {top['count']} 次，建议连续 {days} 天安排短时专项训练。"
            )
        else:
            suggestions.append("连续记录 2-3 天学习备忘录，Agent 才能识别稳定薄弱点并调整计划权重。")

        latest_memo = self.latest_learning_memo()
        memo_problems = self._split_points(
            (latest_memo.get("blockers") or latest_memo.get("weak_points")) if latest_memo else ""
        )
        summary_problems = memo_problems or self._recent_summary_problems(data["study_records"])
        if summary_problems:
            suggestions.append(f"最近备忘录仍提到“{summary_problems[0]}”，建议在下一次学习开始时先做 15 分钟修复。")
        elif profile["days_to_exam"] is not None and profile["days_to_exam"] <= 7:
            course = str(profile.get("current_course") or "")
            if course == "大学英语":
                suggestions.append("考试已进入 7 天倒计时，减少新材料扩张，增加真实失分点复盘、关键表达回顾与整组限时训练。")
            elif course in {"Python程序设计", "数据结构"}:
                suggestions.append("考试已进入 7 天倒计时，减少新内容扩张，增加易错边界回顾、调试复盘与限时实现。")
            else:
                suggestions.append("考试已进入 7 天倒计时，减少新内容，增加薄弱点复盘、关键条件清单与限时模拟。")
        else:
            suggestions.append("每次备忘录至少记录一个具体卡点，下一份计划会优先安排到前两天。")

        if profile["has_study_record_today"]:
            suggestions.append("今日学习备忘录已保存，Agent 不会重复催促；明早计划会读取其中的优先级。")
        else:
            suggestions.append("今日尚无学习备忘录，建议晚上记录完成内容、卡点和明日优先级，保持记忆连续。")
        return suggestions[:3]

    def recent_study_records(self, limit: int = 3) -> list[dict[str, Any]]:
        return list(reversed(self.load()["study_records"][-limit:]))

    def recent_learning_memos(self, limit: int = 7) -> list[dict[str, Any]]:
        return self.learning_memos(days=7, limit=limit)

    def learning_trends(self, days: int = 7) -> dict[str, Any]:
        """Summarize observable learning outcomes without inventing missing data."""
        window = max(int(days or 7), 1)
        cutoff = date.today() - timedelta(days=window - 1)
        data = self.load()
        memos = [
            item
            for item in data.get("learning_memos", [])
            if self._parse_date(item.get("date")) >= cutoff
        ]

        outcomes: dict[tuple[str, str], str] = {}
        adjustment_count = 0
        for state in data.get("action_states", []):
            if self._parse_date(state.get("date")) < cutoff:
                continue
            for entry in state.get("feedback_history", []):
                if not isinstance(entry, dict):
                    continue
                created = self._parse_datetime(entry.get("created_at"))
                if created.date() < cutoff:
                    continue
                feedback = str(entry.get("feedback") or "")
                title = str(entry.get("title") or entry.get("knowledge_point") or "学习行动")
                outcomes[(created.date().isoformat(), title)] = feedback
                if feedback in {"time_short", "difficult"}:
                    adjustment_count += 1

        completed_actions = sum(1 for result in outcomes.values() if result == "completed")
        tracked_actions = len(outcomes)
        if tracked_actions:
            completion_rate = round(completed_actions / tracked_actions * 100)
        else:
            completed_items = sum(len(self._split_points(item.get("completed_tasks"))) for item in memos)
            unfinished_items = sum(len(self._split_points(item.get("unfinished_tasks"))) for item in memos)
            total_items = completed_items + unfinished_items
            completion_rate = round(completed_items / total_items * 100) if total_items else 0

        deferred_tasks = {
            point
            for memo in memos
            for point in self._split_points(memo.get("unfinished_tasks"))
            if self._valid_memory_point(point)
        }

        weak_counts: Counter[str] = Counter()
        recent_counts: Counter[str] = Counter()
        earlier_counts: Counter[str] = Counter()
        recent_cutoff = date.today() - timedelta(days=min(2, window - 1))
        for memo in memos:
            memo_date = self._parse_date(memo.get("date"))
            for point in self._split_points(memo.get("weak_points")):
                if not self._valid_memory_point(point):
                    continue
                weak_counts[point] += 1
                if memo_date >= recent_cutoff:
                    recent_counts[point] += 1
                else:
                    earlier_counts[point] += 1

        top_weak_point = weak_counts.most_common(1)[0][0] if weak_counts else "尚未形成"
        if top_weak_point == "尚未形成" or len(memos) < 2:
            weak_point_trend = "数据积累中"
        else:
            recent_value = recent_counts[top_weak_point]
            earlier_value = earlier_counts[top_weak_point]
            if recent_value < earlier_value:
                weak_point_trend = "近期出现次数下降"
            elif recent_value > earlier_value:
                weak_point_trend = "近期仍需重点关注"
            else:
                weak_point_trend = "近期保持稳定"

        memo_dates = sorted({self._parse_date(item.get("date")) for item in memos}, reverse=True)
        record_streak = 0
        if memo_dates and (date.today() - memo_dates[0]).days <= 1:
            expected = memo_dates[0]
            for memo_date in memo_dates:
                if memo_date != expected:
                    break
                record_streak += 1
                expected -= timedelta(days=1)

        return {
            "days": window,
            "completion_rate": completion_rate,
            "completed_actions": completed_actions,
            "tracked_actions": tracked_actions,
            "deferred_tasks": len(deferred_tasks),
            "top_weak_point": top_weak_point,
            "weak_point_trend": weak_point_trend,
            "agent_adjustments": adjustment_count,
            "record_streak": record_streak,
            "record_count": len(memos),
        }

    def _current_course(
        self,
        data: dict[str, Any],
        active_plan: dict[str, Any] | None,
        user_profile: dict[str, Any] | None = None,
    ) -> str:
        if user_profile:
            courses = user_profile.get("main_courses", [])
            if isinstance(courses, list) and courses:
                return str(courses[0])
        if active_plan:
            return str(active_plan.get("course", "未设置"))
        for memo in reversed(data.get("learning_memos", [])):
            courses = memo.get("courses", [])
            if isinstance(courses, list) and courses:
                return str(courses[0])
        return "未设置"

    def _days_to_exam(
        self,
        active_plan: dict[str, Any] | None,
        user_profile: dict[str, Any] | None = None,
    ) -> int | None:
        profile_exam_date = (user_profile or {}).get("exam_date")
        if profile_exam_date:
            return max((self._parse_date(profile_exam_date) - date.today()).days, 0)
        if not active_plan:
            return None
        return max((self._parse_date(active_plan.get("exam_date")) - date.today()).days, 0)

    def _daily_hours(
        self,
        active_plan: dict[str, Any] | None,
        user_profile: dict[str, Any] | None = None,
    ) -> float:
        profile_hours = (user_profile or {}).get("daily_hours")
        if profile_hours is not None:
            try:
                return float(profile_hours)
            except (TypeError, ValueError):
                pass
        if not active_plan:
            return 2.0
        days = active_plan.get("plan", {}).get("daily_plan", [])
        if not days:
            return 2.0
        try:
            return float(days[0].get("duration_hours", 2.0))
        except (TypeError, ValueError):
            return 2.0

    def _recent_learning_status(
        self, records: list[dict[str, Any]], has_today: bool
    ) -> str:
        if has_today:
            return "今日已记录，学习反馈连续"
        if not records:
            return "暂无学习备忘录，个性化依据不足"
        latest = self._parse_datetime(records[-1].get("created_at")).date()
        gap = (date.today() - latest).days
        return "今日尚未记录备忘录，近期有学习记录" if gap <= 2 else f"学习记录已中断 {gap} 天"

    def _recent_summary_problems(self, records: list[dict[str, Any]]) -> list[str]:
        result: list[str] = []
        for record in reversed(records[-3:]):
            problems = record.get("problems", [])
            if isinstance(problems, str):
                problems = [problems]
            for problem in problems:
                text = str(problem).strip()
                if text and text not in result:
                    result.append(text)
        return result

    def _weak_point_action(self, count: int) -> str:
        if count >= 3:
            return "设为最高优先级，连续 2 天专项训练并做同类题复盘"
        if count == 2:
            return "安排一次专题训练，并在次日做间隔复习"
        return "加入下一次复习清单，观察是否重复出现"

    def _valid_memory_point(self, value: Any) -> bool:
        text = str(value or "").strip()
        if not text or len(text) > 40:
            return False
        if any(
            marker in text
            for marker in ("今日内容已记录", "系统会判断", "历史薄弱点仍集中")
        ):
            return False
        if text.isascii() and text.isalpha() and len(text) < 4:
            return False
        return True

    def _split_points(self, value: Any) -> list[str]:
        if isinstance(value, list):
            values = value
        else:
            values = re.split(r"[\n,，、；;]+", str(value or ""))
        result: list[str] = []
        for item in values:
            text = str(item).strip()
            if text and text not in result:
                result.append(text)
        return result

    def _safe_hours(self, value: Any) -> float:
        try:
            return max(0.0, min(float(value), 24.0))
        except (TypeError, ValueError):
            return 0.0

    def _parse_datetime(self, value: Any) -> datetime:
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return datetime.min

    def _parse_date(self, value: Any) -> date:
        try:
            return date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            return date.min

    def _same_course(self, left: Any, right: Any) -> bool:
        left_text = str(left or "").strip()
        right_text = str(right or "").strip()
        return bool(
            left_text
            and right_text
            and (left_text == right_text or left_text in right_text or right_text in left_text)
        )

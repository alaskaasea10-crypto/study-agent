from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from study_agent.agents.priority_engine import LearningPriorityEngine
from study_agent.memory.storage import JsonMemoryStore


class ProactiveScheduler:
    """Generate a campus-friendly daily study timeline from plans and memory."""

    TIMELINE_VERSION = "study_timeline_2026_07"

    def __init__(self, memory: JsonMemoryStore | None = None) -> None:
        self.memory = memory or JsonMemoryStore()

    def generate_cards(
        self, now: datetime | None = None, simulate: bool = False
    ) -> list[dict[str, Any]]:
        current = now or datetime.now()
        data = self.memory.load()
        profile = self.memory.learning_profile()
        profile["user_profile"] = self.memory.user_profile() or {}
        profile["due_vocabulary"] = self.memory.due_vocabulary(current)
        profile["today_action_state"] = self.memory.today_action_state(
            course=str(profile.get("current_course") or "")
        ) or {}
        profile["priority_decision"] = LearningPriorityEngine(self.memory).decide(
            course=str(profile.get("current_course") or "当前课程")
        )

        if simulate:
            cards = [
                self._morning_study_card(profile),
                self._lunch_rest_card(data),
                self._afternoon_study_card(profile),
                self._dinner_rest_card(profile),
                self._evening_review_card(profile),
            ]
        else:
            cards = [self._card_for_current_time(current, data, profile)]

        triggered_by = "demo_timeline" if simulate else "time_context"
        for card in cards:
            card["triggered_by"] = triggered_by
            card["scheduled_for"] = self._scheduled_for(current, card)
            card["action_status"] = str(
                profile.get("today_action_state", {}).get("action_status") or "pending"
            )
            card["event_key"] = ":".join(
                (
                    current.date().isoformat(),
                    self.TIMELINE_VERSION,
                    str(card.get("time_label") or card.get("title")),
                )
            )
            self.memory.save_scheduler_event(card)
        return cards

    def _card_for_current_time(
        self, current: datetime, data: dict[str, Any], profile: dict[str, Any]
    ) -> dict[str, Any]:
        if self._in_window(current, 8, 0, 11, 30):
            return self._morning_study_card(profile)
        if self._in_window(current, 11, 30, 13, 30):
            return self._lunch_rest_card(data)
        if self._in_window(current, 14, 0, 17, 30):
            return self._afternoon_study_card(profile)
        if self._in_window(current, 17, 30, 19, 0):
            return self._dinner_rest_card(profile)
        if self._in_window(current, 19, 0, 22, 0):
            return self._evening_review_card(profile)
        return self._non_learning_card(profile)

    def _base_card(
        self,
        trigger: str,
        title: str,
        message: str,
        action: str,
        priority: str,
        related_memory: Any,
        time_label: str,
    ) -> dict[str, Any]:
        return {
            "id": str(uuid4()),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "trigger": trigger,
            "title": title,
            "message": message,
            "suggested_action": action,
            "priority": priority,
            "related_memory": related_memory,
            "time_label": time_label,
            "timeline_version": self.TIMELINE_VERSION,
        }

    def _morning_study_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        point = self._top_focus(profile)
        course = profile["current_course"]
        days = profile["days_to_exam"]
        user_profile = profile.get("user_profile", {})
        preference = user_profile.get("study_preference", "时间不固定")
        light = self._is_light_day(user_profile)
        reduced = self._needs_reduced_load(profile)
        countdown = f"距离{course}考试还有 {days} 天。" if days is not None else ""
        action_state = profile.get("today_action_state", {})
        action_status = str(action_state.get("action_status") or "pending")
        if action_status == "completed":
            workload = "今天的核心行动已经完成，早上不再追加高强度任务，只需查看计划是否有轻量收尾项。"
        elif action_status == "reduced":
            workload = "你反馈过时间不足，Agent 已把当前任务压缩为 15-25 分钟轻量版本。"
        elif action_status == "needs_support":
            workload = "你反馈当前内容仍有困难，Agent 已暂停原任务，先完成一个基础补强行动。"
        elif reduced:
            workload = "最近连续几天学习状态较吃力，今天主动减少任务量，只完成一个最关键任务并留出恢复时间。"
        else:
            workload = "今天可学习时间较少，建议只完成一个最关键任务。" if light else "建议先打开今日计划，完成一个最高优先级主题。"
        unfinished_hint = self._unfinished_hint(profile)
        vocabulary_hint = self._vocabulary_hint(profile, "早上")
        return self._base_card(
            "早上第一个主要学习时段",
            "早上学习启动",
            f"早上好，现在适合开始今天的第一个学习时段。{countdown}{workload}例如“{point}”。{unfinished_hint}{vocabulary_hint}",
            self._suggested_action(profile, f"打开今日计划，先完成“{point}”相关的一个核心任务"),
            self._study_priority(profile, preferred=preference == "早上效率高", default="medium"),
            self._related_focus(profile),
            "早上 08:00-11:30",
        )

    def _lunch_rest_card(self, data: dict[str, Any]) -> dict[str, Any]:
        point = self._latest_memo_focus(data)
        return self._base_card(
            "午餐和午休时间",
            "午餐与午休",
            f"现在是午餐和休息时间，不建议安排重学习。可以在饭后用 5-10 分钟回看“{point}”，或者直接休息，为下午学习恢复精力。",
            "优先午餐和午休；只做 5-10 分钟轻量回看",
            "low",
            point,
            "午餐 11:30-13:30",
        )

    def _afternoon_study_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        point = self._top_focus(profile)
        user_profile = profile.get("user_profile", {})
        preference = user_profile.get("study_preference", "时间不固定")
        light = self._is_light_day(user_profile)
        reduced = self._needs_reduced_load(profile)
        action_status = str(profile.get("today_action_state", {}).get("action_status") or "pending")
        message = (
            "今天的核心行动已经完成，下午不再追加专题训练；可以散步、休息或只做 5 分钟回顾。"
            if action_status == "completed"
            else f"你反馈过时间不足，下午只需继续“{point}”的轻量版本，控制在 15-25 分钟。"
            if action_status == "reduced"
            else f"你反馈“{point}”仍有困难，下午先完成基础补强和一个最小迁移练习，不直接回到高难度任务。"
            if action_status == "needs_support"
            else
            f"最近学习状态连续偏低，下午只安排一组“{point}”核心练习，完成后及时休息，不追加新任务。"
            if reduced
            else
            f"下午适合进行专题训练和刷题。建议完成今日计划中的核心练习任务，并针对最近的高频薄弱点“{point}”做专项突破。"
            if not light
            else f"下午适合做一个轻量专项。建议只完成“{point}”相关的 1 组小练习，避免任务过载。"
        )
        message += self._vocabulary_hint(profile, "下午")
        return self._base_card(
            "下午第二个主要学习时段",
            "下午专注学习",
            message,
            self._suggested_action(profile, f"完成一组“{point}”专题训练，并记录错因或完成率"),
            self._study_priority(profile, preferred=preference == "下午效率高", default="medium"),
            self._related_focus(profile),
            "下午 14:00-17:30",
        )

    def _dinner_rest_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        return self._base_card(
            "晚餐和短暂放松时间",
            "晚餐与休息",
            "现在适合吃晚餐和短暂放松，不建议继续高强度学习。可以简单回顾下午完成了什么，晚上再做总结复盘。",
            "晚餐和放松优先；只简单回顾下午完成情况",
            "low",
            profile["current_course"],
            "晚餐 17:30-19:00",
        )

    def _evening_review_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        has_today = profile["has_study_record_today"]
        user_profile = profile.get("user_profile", {})
        preference = user_profile.get("study_preference", "时间不固定")
        if has_today:
            message = "今天的学习备忘录已经记录，我不会重复提醒。晚上可以轻量回顾今日卡点、查看明日第一项任务，然后按计划休息。"
            action = "查看明日优先级，轻量收尾"
            related: Any = "今日学习备忘录已记录"
        else:
            message = "晚上适合做一天收尾。请记录今天学了什么、遇到的卡点和明天要补强什么，方便我明天调整计划。"
            action = "保存今日学习备忘录"
            related = "今日尚无学习记录"
        if preference == "晚上效率高":
            message += " 你的学习偏好是晚上效率高，可以在总结后补一个短时重点突破。"
        if str(profile.get("today_action_state", {}).get("action_status") or "") == "completed":
            message += " 今日核心行动已经完成，今晚不再追加高强度任务。"
        message += self._vocabulary_hint(profile, "晚上")
        return self._base_card(
            "晚上总结与复盘时间",
            "晚上总结复盘",
            message,
            action,
            "medium",
            related,
            "晚上 19:00-22:00",
        )

    def _non_learning_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        days = profile["days_to_exam"]
        priority = "high" if days == 0 else "low"
        message = (
            "现在属于非学习时间，建议休息，不安排高强度学习任务。"
            if days != 0
            else "今天就是考试日。现在仍建议保持休息，只做极轻量清单确认。"
        )
        return self._base_card(
            "非学习时间",
            "非学习时间休息提醒",
            message,
            "休息为主；如有必要，只查看明日或考试清单",
            priority,
            profile["current_course"],
            "非学习时间 22:00-08:00",
        )

    def _study_priority(
        self, profile: dict[str, Any], preferred: bool = False, default: str = "medium"
    ) -> str:
        action_status = str(profile.get("today_action_state", {}).get("action_status") or "pending")
        if action_status == "completed":
            return "low"
        if action_status == "reduced":
            return "medium"
        days = profile["days_to_exam"]
        weak_points = self._usable_weak_points(profile)
        top_count = int(weak_points[0].get("count", 0)) if weak_points else 0
        if preferred:
            return "high"
        if days is not None and days <= 7:
            return "high"
        if top_count >= 2:
            return "high"
        if not profile["has_study_record_today"]:
            return "high"
        return default

    def _top_focus(self, profile: dict[str, Any]) -> str:
        priority_decision = profile.get("priority_decision", {})
        selected = (
            priority_decision.get("selected", {})
            if isinstance(priority_decision, dict)
            and isinstance(priority_decision.get("selected"), dict)
            else {}
        )
        selected_point = str(selected.get("knowledge_point") or "").strip()
        if self._valid_focus(selected_point):
            return selected_point
        action_state = profile.get("today_action_state", {})
        state_point = str(action_state.get("knowledge_point") or "").strip()
        if self._valid_focus(state_point):
            return state_point
        weak_points = self._usable_weak_points(profile)
        if weak_points:
            return str(weak_points[0].get("knowledge_point", "高频薄弱点"))
        textbook_profile = profile.get("textbook_profile", {})
        recommended = textbook_profile.get("recommended_chapters", [])
        if recommended:
            return str(recommended[0])
        return "今日计划核心章节"

    def _related_focus(self, profile: dict[str, Any]) -> Any:
        priority_decision = profile.get("priority_decision", {})
        selected = (
            priority_decision.get("selected", {})
            if isinstance(priority_decision, dict)
            and isinstance(priority_decision.get("selected"), dict)
            else {}
        )
        action_state = profile.get("today_action_state", {})
        if action_state:
            return {
                "knowledge_point": selected.get("knowledge_point") or action_state.get("knowledge_point"),
                "action_status": action_state.get("action_status"),
                "last_feedback": action_state.get("last_feedback"),
                "decision_source": selected.get("source"),
            }
        if selected:
            return {
                "knowledge_point": selected.get("knowledge_point"),
                "decision_source": selected.get("source"),
            }
        weak_points = self._usable_weak_points(profile)
        if weak_points:
            top = weak_points[0]
            return {
                "knowledge_point": top.get("knowledge_point"),
                "count": top.get("count"),
                "source": top.get("source"),
            }
        return profile.get("textbook_profile", {}).get("textbook_name") or "今日学习计划"

    def _usable_weak_points(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        weak_points = profile.get("top_weak_points", [])
        if not isinstance(weak_points, list):
            return []
        return [
            item
            for item in weak_points
            if isinstance(item, dict) and self._valid_focus(item.get("knowledge_point"))
        ]

    @staticmethod
    def _valid_focus(value: Any) -> bool:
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

    def _is_light_day(self, user_profile: dict[str, Any]) -> bool:
        try:
            return float(user_profile.get("daily_hours", 2.0)) < 1
        except (TypeError, ValueError):
            return False

    def _needs_reduced_load(self, profile: dict[str, Any]) -> bool:
        risks = profile.get("memo_risks", {})
        return isinstance(risks, dict) and int(risks.get("poor_status_streak", 0) or 0) >= 2

    def _unfinished_hint(self, profile: dict[str, Any]) -> str:
        memo = profile.get("yesterday_learning_memo")
        if not isinstance(memo, dict):
            return ""
        unfinished = str(memo.get("unfinished_tasks") or "").strip()
        if not unfinished:
            return ""
        first = unfinished.replace("\n", "，").split("，")[0].split("、")[0].strip()
        return f" 昨天未完成“{first}”，建议把它作为今天第一项待办。" if first else ""

    def _latest_memo_focus(self, data: dict[str, Any]) -> str:
        memos = data.get("learning_memos", [])
        if not isinstance(memos, list) or not memos:
            return "一个卡点或一条计划备注"
        latest = memos[-1] if isinstance(memos[-1], dict) else {}
        for field in ("blockers", "weak_points", "tomorrow_focus", "tomorrow_priority"):
            value = str(latest.get(field) or "").strip()
            if value:
                return value.replace("\n", "，").split("，")[0].split("、")[0].strip()
        return "最近学习备忘录"

    def _vocabulary_hint(self, profile: dict[str, Any], period: str) -> str:
        due = profile.get("due_vocabulary", [])
        if not isinstance(due, list) or not due:
            return ""
        words = [str(item.get("word", "")).strip() for item in due if isinstance(item, dict) and item.get("word")]
        if not words:
            return ""
        shown = "、".join(words[:5])
        suffix = f"等 {len(words)} 个" if len(words) > 5 else f"，共 {len(words)} 个"
        minutes = max(5, min(15, len(words) * 2))
        lead = "今晚" if period == "晚上" else f"{period}"
        return f" {lead}有到期生词：{shown}{suffix}，建议用约 {minutes} 分钟完成释义回忆和例句朗读。"

    @staticmethod
    def _suggested_action(profile: dict[str, Any], fallback: str) -> str:
        state = profile.get("today_action_state", {})
        status = str(state.get("action_status") or "pending")
        point = str(state.get("knowledge_point") or "当前主题")
        if status == "completed":
            return "不追加高强度任务；只查看晚间复盘清单"
        if status == "reduced":
            return f"继续“{point}”的 15-25 分钟轻量版本"
        if status == "needs_support":
            return f"先完成“{point}”基础补强，再决定是否恢复原任务"
        return fallback

    @staticmethod
    def _scheduled_for(current: datetime, card: dict[str, Any]) -> str:
        title = str(card.get("title") or "")
        start_times = {
            "早上学习启动": "08:00",
            "午餐与午休": "11:30",
            "下午专注学习": "14:00",
            "晚餐与休息": "17:30",
            "晚上总结复盘": "19:00",
            "非学习时间休息提醒": current.strftime("%H:%M"),
        }
        return f"{current.date().isoformat()} {start_times.get(title, current.strftime('%H:%M'))}"

    def _in_window(
        self,
        current: datetime,
        start_hour: int,
        start_minute: int,
        end_hour: int,
        end_minute: int,
    ) -> bool:
        minutes = current.hour * 60 + current.minute
        start = start_hour * 60 + start_minute
        end = end_hour * 60 + end_minute
        return start <= minutes < end

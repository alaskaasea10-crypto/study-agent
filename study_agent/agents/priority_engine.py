from __future__ import annotations

from datetime import date
from typing import Any

from study_agent.memory.storage import JsonMemoryStore


class LearningPriorityEngine:
    """Create one shared learning priority for plans, actions, and reminders."""

    def __init__(self, memory: JsonMemoryStore | None = None) -> None:
        self.memory = memory or JsonMemoryStore()

    def decide(
        self,
        course: str,
        today_plan: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = context or self.memory.recent_context()
        profile = context.get("profile") if isinstance(context.get("profile"), dict) else {}
        if not profile:
            profile = self.memory.learning_profile()
        today_plan = today_plan or self._today_plan()
        action_state = self.memory.today_action_state(course=course) or {}
        yesterday = context.get("yesterday_learning_memo")
        if not isinstance(yesterday, dict) or not self._memo_matches_course(yesterday, course):
            yesterday = {}
        memo_risks = context.get("memo_risks") if isinstance(context.get("memo_risks"), dict) else {}
        weak_points = context.get("weak_points") if isinstance(context.get("weak_points"), list) else []
        user_profile = context.get("user_profile") if isinstance(context.get("user_profile"), dict) else {}
        textbook_profile = (
            context.get("textbook_profile")
            if isinstance(context.get("textbook_profile"), dict)
            else {}
        )
        days_left = profile.get("days_to_exam")

        candidates: list[dict[str, Any]] = []

        def add(
            title: Any,
            source: str,
            score: float,
            reason: str,
            count: int = 1,
        ) -> None:
            raw = self._first(title)
            if not self._valid_focus(raw):
                return
            point = self.normalize_focus(course, raw)
            urgency = 10 if isinstance(days_left, int) and days_left <= 7 else 0
            candidates.append(
                {
                    "title": raw,
                    "knowledge_point": point,
                    "source": source,
                    "score": round(score + urgency, 1),
                    "reason": reason,
                    "repeat": min(max(int(count or 1), 1), 3),
                }
            )

        action_status = str(action_state.get("action_status") or "")
        action_point = action_state.get("knowledge_point") or action_state.get("last_action_title")
        if action_status == "needs_support":
            add(action_point, "feedback_difficult", 120, "刚刚反馈仍有困难，需要先暂停原任务并补基础。")
        elif action_status == "reduced":
            add(action_point, "feedback_time_short", 115, "刚刚反馈时间不足，需要继续轻量版本。")

        for field, source, score, reason in (
            ("tomorrow_priority", "memo_priority", 100, "昨日备忘录已将它设为明日最高优先级。"),
            ("unfinished_tasks", "memo_unfinished", 94, "昨日任务尚未完成，需要优先续做。"),
            ("blockers", "memo_blocker", 90, "昨日记录了具体卡点，需要先解除阻塞。"),
            ("weak_points", "memo_weak", 86, "昨日记录为薄弱项，需要尽快巩固。"),
            ("tomorrow_focus", "memo_focus", 82, "昨日已把它列入次日补强范围。"),
        ):
            for value in self._split_points(yesterday.get(field)):
                add(value, source, score, reason)

        for item in memo_risks.get("repeated_unfinished_tasks", []):
            if not isinstance(item, dict):
                continue
            count = max(int(item.get("days", 2) or 2), 2)
            add(
                item.get("task"),
                "repeated_unfinished",
                88 + min(count, 5),
                f"该任务已连续 {count} 天未完成，需要降低积压风险。",
                count,
            )

        for item in weak_points:
            if not isinstance(item, dict):
                continue
            count = max(int(item.get("count", 1) or 1), 1)
            add(
                item.get("knowledge_point"),
                "weak_point",
                64 + min(count, 5) * 5,
                f"记忆中心记录该薄弱点出现 {count} 次。",
                count,
            )

        for value in self._list(user_profile.get("weak_points")):
            add(value, "profile", 62, "学习画像将它标记为自评薄弱点。")

        if today_plan:
            add(
                today_plan.get("knowledge_point") or today_plan.get("theme"),
                "today_plan",
                55,
                "它是今日学习计划中的核心主题。",
            )

        textbook_course = str(textbook_profile.get("course") or "").strip()
        if textbook_course and self._same_course(course, textbook_course):
            for value in self._list(textbook_profile.get("recommended_chapters"))[:3]:
                add(value, "textbook", 40, "当前教材画像建议优先复习该章节。")

        ranked = self._deduplicate(candidates)
        fallback_point = self._fallback_point(course, today_plan)
        selected = ranked[0] if ranked else {
            "title": fallback_point if today_plan else "先生成一份学习计划",
            "knowledge_point": fallback_point,
            "source": "today_plan" if today_plan else "missing_plan",
            "score": 0.0,
            "reason": "当前记忆样本不足，先执行已有计划。" if today_plan else "当前尚无可执行计划。",
            "repeat": 1,
        }
        signals = self._signals(days_left, yesterday, weak_points, memo_risks, action_status)
        return {
            "course": course,
            "selected": selected,
            "candidates": ranked[:8],
            "candidate_count": len(ranked),
            "signals": signals,
            "generated_at": date.today().isoformat(),
        }

    @staticmethod
    def normalize_focus(course: str, value: Any) -> str:
        text = str(value or "").strip()
        mappings: list[tuple[str, tuple[str, ...]]] = []
        if course == "大学英语":
            mappings = [
                ("关系词选择", ("where", "which", "who", "whom", "whose", "关系代词", "关系副词", "关系词选择")),
                ("长难句分析", ("长难句", "句子主干", "修饰成分", "句子结构", "从句")),
                ("阅读理解", ("阅读", "定位", "主旨", "证据", "干扰项", "选项")),
                ("听力", ("听力", "精听", "听辨", "跟读")),
                ("写作", ("写作", "作文", "段落输出")),
                ("翻译", ("翻译", "汉译英", "英译汉")),
                ("词汇", ("词汇", "单词", "搭配", "熟词")),
                ("语法", ("语法", "时态", "语态", "主谓一致")),
            ]
        elif course in {"高等数学", "线性代数", "概率论与数理统计"}:
            mappings = [
                ("极限计算", ("极限", "无穷小")),
                ("导数与微分", ("导数", "微分", "求导")),
                ("积分", ("积分",)),
                ("矩阵运算", ("矩阵",)),
                ("概率计算", ("概率", "随机变量", "分布")),
            ]
        elif course in {"Python程序设计", "数据结构"}:
            mappings = [
                ("循环与边界", ("循环", "range", "边界")),
                ("条件分支", ("条件", "分支", "if")),
                ("函数与作用域", ("函数", "参数", "作用域")),
                ("数据结构实现", ("链表", "栈", "队列", "树", "图")),
            ]
        lowered = text.lower()
        for label, markers in mappings:
            if any(marker.lower() in lowered for marker in markers):
                return label
        return text or "当前课程"

    @classmethod
    def sanitize_plan_day(
        cls,
        course: str,
        day: dict[str, Any] | None,
        index: int = 0,
    ) -> dict[str, Any] | None:
        """Replace stale placeholder topics while preserving the day's real content."""
        if not isinstance(day, dict):
            return day
        cleaned = dict(day)
        original = str(cleaned.get("knowledge_point") or "").strip()
        theme = str(cleaned.get("theme") or "").strip()
        if not cls._is_placeholder(original) and not cls._is_placeholder(theme):
            return cleaned

        replacement = cls._fallback_point(course, cleaned, index)
        placeholders = {
            original,
            "未设置 核心概念",
            "未设置 高频题型",
            "未设置 综合复盘",
            "当前课程",
        }
        placeholders = {item for item in placeholders if item}

        def replace_text(value: Any) -> str:
            text = str(value or "")
            for placeholder in placeholders:
                text = text.replace(placeholder, replacement)
            return text

        cleaned["knowledge_point"] = replacement
        cleaned["theme"] = replace_text(theme) or replacement
        if cls._is_placeholder(cleaned.get("chapter")):
            cleaned["chapter"] = replacement
        for field in ("focus_reason", "proactive_hint", "checkpoint"):
            if field in cleaned:
                cleaned[field] = replace_text(cleaned.get(field))
        tasks = cleaned.get("tasks", [])
        if isinstance(tasks, list):
            cleaned["tasks"] = [replace_text(task) for task in tasks]
        adjusted_tasks = cleaned.get("agent_adjusted_tasks", [])
        if isinstance(adjusted_tasks, list):
            cleaned["agent_adjusted_tasks"] = [replace_text(task) for task in adjusted_tasks]
        return cleaned

    @staticmethod
    def _deduplicate(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        best: dict[str, dict[str, Any]] = {}
        for candidate in candidates:
            key = str(candidate.get("knowledge_point") or candidate.get("title") or "").strip()
            if not key:
                continue
            current = best.get(key)
            if current is None or float(candidate.get("score", 0)) > float(current.get("score", 0)):
                best[key] = candidate
            elif current is not None:
                current["repeat"] = max(int(current.get("repeat", 1)), int(candidate.get("repeat", 1)))
        return sorted(best.values(), key=lambda item: float(item.get("score", 0)), reverse=True)

    @staticmethod
    def _signals(
        days_left: Any,
        yesterday: dict[str, Any],
        weak_points: list[Any],
        memo_risks: dict[str, Any],
        action_status: str,
    ) -> list[str]:
        signals: list[str] = []
        if isinstance(days_left, int):
            signals.append(f"考试倒计时 {days_left} 天")
        if yesterday:
            signals.append("已读取昨日学习备忘录")
        if weak_points:
            signals.append(f"已比较 {len(weak_points)} 个记忆薄弱点")
        if memo_risks.get("repeated_unfinished_tasks"):
            signals.append("检测到连续积压任务")
        if action_status in {"needs_support", "reduced"}:
            signals.append("已读取刚刚的行动反馈")
        return signals or ["已读取当前课程和今日计划"]

    def _today_plan(self) -> dict[str, Any] | None:
        active = self.memory.latest_active_plan()
        plan = active.get("plan", {}) if isinstance(active, dict) else {}
        days = plan.get("daily_plan", []) if isinstance(plan, dict) else []
        today_text = date.today().isoformat()
        return next(
            (item for item in days if isinstance(item, dict) and str(item.get("date")) == today_text),
            next((item for item in days if isinstance(item, dict) and str(item.get("date", "")) > today_text), None),
        )

    @staticmethod
    def _memo_matches_course(memo: dict[str, Any], course: str) -> bool:
        courses = memo.get("courses", [])
        if not isinstance(courses, list) or not courses:
            return True
        normalized = str(course).replace("程序设计", "").replace("基础", "")
        return any(
            normalized in str(item).replace("程序设计", "").replace("基础", "")
            or str(item).replace("程序设计", "").replace("基础", "") in normalized
            for item in courses
        )

    @staticmethod
    def _same_course(left: Any, right: Any) -> bool:
        first = str(left or "").replace("程序设计", "").replace("基础", "").strip()
        second = str(right or "").replace("程序设计", "").replace("基础", "").strip()
        return bool(first and second and (first in second or second in first))

    @classmethod
    def _fallback_point(
        cls,
        course: str,
        day: dict[str, Any] | None,
        index: int = 0,
    ) -> str:
        day = day or {}
        chapter = str(day.get("chapter") or "").strip()
        if chapter and not cls._is_placeholder(chapter):
            return chapter
        defaults = {
            "高等数学": ["函数与极限", "导数与微分", "不定积分", "定积分"],
            "线性代数": ["行列式", "矩阵", "线性方程组", "特征值与特征向量"],
            "概率论与数理统计": ["随机事件与概率", "随机变量及其分布", "数字特征", "参数估计"],
            "大学英语": ["词汇与语境", "长难句分析", "阅读理解", "听力"],
            "Python程序设计": ["Python基础语法", "循环结构", "函数", "异常处理"],
            "数据结构": ["线性表", "栈与队列", "树与二叉树", "图"],
        }
        options = defaults.get(course, ["课程核心内容"])
        return options[index % len(options)]

    @staticmethod
    def _split_points(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        text = str(value or "").strip()
        if not text:
            return []
        for separator in ("，", "、", "；", ";", "\n"):
            text = text.replace(separator, ",")
        return [item.strip() for item in text.split(",") if item.strip()]

    @classmethod
    def _first(cls, value: Any) -> str:
        values = cls._split_points(value)
        return values[0] if values else ""

    @staticmethod
    def _list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return LearningPriorityEngine._split_points(value)

    @staticmethod
    def _valid_focus(value: Any) -> bool:
        text = str(value or "").strip()
        return bool(
            text
            and text not in {"暂无", "无", "未填写", "尚未识别", "未分类", "当前课程"}
            and not LearningPriorityEngine._is_placeholder(text)
        )

    @staticmethod
    def _is_placeholder(value: Any) -> bool:
        text = str(value or "").strip()
        return bool(
            "未设置" in text
            or text in {"当前课程", "课程核心内容：核心概念", "课程知识框架与核心概念"}
        )

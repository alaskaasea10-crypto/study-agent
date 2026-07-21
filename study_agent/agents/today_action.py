from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from study_agent.agents.priority_engine import LearningPriorityEngine
from study_agent.memory.storage import JsonMemoryStore


class TodayActionAgent:
    """Select one explainable next action from the current learning state."""

    def __init__(self, memory: JsonMemoryStore | None = None) -> None:
        self.memory = memory or JsonMemoryStore()

    def decide(self, user_profile: dict[str, Any] | None = None) -> dict[str, Any]:
        profile = self.memory.learning_profile()
        user_profile = user_profile or self.memory.user_profile() or {}
        active_plan = self._active_plan(user_profile)
        today_plan = self._today_plan(active_plan)
        yesterday = self.memory.latest_learning_memo(date.fromordinal(date.today().toordinal() - 1)) or {}
        memo_risks = profile.get("memo_risks", {}) if isinstance(profile.get("memo_risks"), dict) else {}
        raw_weak_points = profile.get("top_weak_points", []) if isinstance(profile.get("top_weak_points"), list) else []
        weak_points = [
            item for item in raw_weak_points
            if isinstance(item, dict) and self._valid_focus(item.get("knowledge_point"))
        ]

        course = str(
            self._first(user_profile.get("main_courses"))
            or (active_plan or {}).get("course")
            or profile.get("current_course")
            or "当前课程"
        )
        today_plan = LearningPriorityEngine.sanitize_plan_day(course, today_plan)
        if yesterday and not self._memo_matches_course(yesterday, course):
            yesterday = {}
        days_left = profile.get("days_to_exam")
        daily_hours = self._number(profile.get("daily_hours"), self._number(user_profile.get("daily_hours"), 2.0))

        has_plan = bool(today_plan)
        plan_id = str((active_plan or {}).get("id") or "")
        action_state = (
            self.memory.today_action_state(course=course, plan_id=plan_id) or {}
            if has_plan
            else {}
        )
        plan_tasks = self._plan_tasks(today_plan)
        action_index = max(int(action_state.get("current_index", 0) or 0), 0)
        action_mode = str(action_state.get("mode") or "normal")
        day_completed = bool(has_plan and plan_tasks and action_index >= len(plan_tasks))
        priority_decision = LearningPriorityEngine(self.memory).decide(
            course=course,
            today_plan=today_plan,
        )
        selected_priority = (
            priority_decision.get("selected", {})
            if isinstance(priority_decision.get("selected"), dict)
            else {}
        )

        if day_completed:
            source, focus = "day_completed", "今日核心任务已完成"
        elif has_plan and action_index > 0 and action_index < len(plan_tasks):
            source, focus = "plan_progress", plan_tasks[action_index]
        elif has_plan:
            source = str(selected_priority.get("source") or "today_plan")
            focus = str(selected_priority.get("title") or selected_priority.get("knowledge_point") or "")
        else:
            source, focus = "missing_plan", "先生成一份学习计划"
        if not focus:
            focus = "先生成一份学习计划"
            source = "missing_plan"

        if source == selected_priority.get("source") and selected_priority.get("knowledge_point"):
            knowledge_point = str(selected_priority["knowledge_point"])
        else:
            knowledge_point = self._resolve_knowledge_point(course, today_plan, focus, weak_points)
        title = focus if source != "weak_point" else f"{focus}专项巩固"
        if source == "plan_progress":
            title = self._task_title(focus)
        if action_mode == "short" and not day_completed:
            title = f"{knowledge_point}轻量续做"
        elif action_mode == "remedial" and not day_completed:
            title = f"{knowledge_point}基础补强"
        expected_minutes = self._expected_minutes(daily_hours, memo_risks, today_plan)
        if action_mode == "short":
            requested_minutes = self._number(action_state.get("available_minutes"), 0)
            expected_minutes = (
                min(25, max(15, round(requested_minutes)))
                if requested_minutes
                else min(25, max(15, expected_minutes // 2))
            )
        elif action_mode == "remedial":
            expected_minutes = min(25, max(20, expected_minutes // 2))
        if day_completed:
            expected_minutes = 0
        reasons = self._reasons(
            days_left=days_left,
            source=source,
            focus=focus,
            weak_points=weak_points,
            memo_risks=memo_risks,
            yesterday=yesterday,
        )
        steps = self._steps(
            course=course,
            today_plan=today_plan,
            title=title,
            knowledge_point=knowledge_point,
            minutes=expected_minutes,
            has_plan=has_plan,
            mode=action_mode,
            action_index=action_index,
        )
        priority = self._priority(days_left, weak_points, memo_risks, source)
        if day_completed:
            priority = "low"

        textbook = profile.get("textbook_profile", {}) if isinstance(profile.get("textbook_profile"), dict) else {}
        if not has_plan:
            textbook = {}
        return {
            "date": date.today().isoformat(),
            "course": course,
            "days_left": days_left,
            "risk_level": profile.get("risk_level", "低"),
            "daily_hours": daily_hours,
            "title": title,
            "knowledge_point": knowledge_point,
            "source": source,
            "priority": priority,
            "expected_minutes": expected_minutes,
            "reasons": reasons,
            "steps": steps,
            "checkpoint": self._checkpoint_for_mode(
                course,
                action_mode,
                knowledge_point,
                (today_plan or {}).get("checkpoint"),
                day_completed,
            ),
            "textbook_name": textbook.get("textbook_name") or "默认教材目录",
            "chapter": (today_plan or {}).get("chapter") or self._first(textbook.get("recommended_chapters")) or "待生成计划后确定",
            "has_plan": has_plan,
            "plan_id": plan_id,
            "action_index": action_index,
            "action_mode": action_mode,
            "action_status": str(action_state.get("action_status") or "pending"),
            "day_completed": day_completed,
            "adjustment_notice": self._adjustment_notice(action_state, day_completed),
            "action_key": f"{date.today().isoformat()}:{plan_id}:{action_index}:{action_mode}:{title}",
            "priority_decision": priority_decision,
            "execution_loop": {
                "signals": priority_decision.get("signals", []),
                "candidate_count": priority_decision.get("candidate_count", 0),
                "selected_reason": selected_priority.get("reason", ""),
                "feedback": action_state.get("last_feedback", ""),
                "action_status": action_state.get("action_status", "pending"),
            },
        }

    def record_feedback(
        self,
        decision: dict[str, Any],
        feedback: str,
        available_minutes: int | None = None,
    ) -> dict[str, Any]:
        if feedback not in {"completed", "time_short", "difficult"}:
            raise ValueError("Unsupported action feedback")

        current = self.memory.latest_learning_memo(date.today()) or {}
        record = {
            "date": date.today().isoformat(),
            "courses": current.get("courses") or [str(decision.get("course") or "当前课程")],
            "learned_content": current.get("learned_content", ""),
            "completed_tasks": current.get("completed_tasks", ""),
            "unfinished_tasks": current.get("unfinished_tasks", ""),
            "strong_points": current.get("strong_points", ""),
            "weak_points": current.get("weak_points", ""),
            "blockers": current.get("blockers", ""),
            "tomorrow_focus": current.get("tomorrow_focus", ""),
            "tomorrow_priority": current.get("tomorrow_priority", ""),
            "study_hours": current.get("study_hours", 0.0),
            "study_status": current.get("study_status", "一般"),
        }
        title = str(decision.get("title") or "今日最高优先级任务")
        point = str(decision.get("knowledge_point") or title)
        plan_id = str(decision.get("plan_id") or "")
        course = str(decision.get("course") or "当前课程")
        state = self.memory.today_action_state(course=course, plan_id=plan_id) or {
            "date": date.today().isoformat(),
            "course": course,
            "plan_id": plan_id,
            "current_index": int(decision.get("action_index", 0) or 0),
            "mode": str(decision.get("action_mode") or "normal"),
            "action_status": "pending",
            "feedback_history": [],
            "processed_feedback_keys": [],
        }
        feedback_key = f"{decision.get('action_key') or title}:{feedback}:{available_minutes or ''}"
        processed = list(state.get("processed_feedback_keys", []))
        duplicate = feedback_key in processed

        if feedback == "completed":
            record["completed_tasks"] = self._append(record["completed_tasks"], title)
            if not str(record["learned_content"]).strip():
                record["learned_content"] = title
            message = "Agent 已记录完成情况，并推进到今天的下一项任务。"
        elif feedback == "time_short":
            record["unfinished_tasks"] = self._append(record["unfinished_tasks"], title)
            record["tomorrow_focus"] = self._append(record["tomorrow_focus"], point)
            record["tomorrow_priority"] = title
            record["study_status"] = "有些吃力"
            target_minutes = min(25, max(15, int(available_minutes or 20)))
            message = f"Agent 已将当前任务拆成 {target_minutes} 分钟轻量版本，并同步调整计划和提醒。"
        elif feedback == "difficult":
            record["weak_points"] = self._append(record["weak_points"], point)
            record["blockers"] = self._append(record["blockers"], f"{title}仍有困难")
            record["tomorrow_focus"] = self._append(record["tomorrow_focus"], point)
            record["tomorrow_priority"] = title
            record["study_status"] = "有些吃力"
            message = "Agent 已暂停原任务，切换为基础补强；该知识点已进入薄弱点记忆。"

        saved = self.memory.save_learning_memo(record, record_id=str(current.get("id") or "") or None)
        if not duplicate:
            processed.append(feedback_key)
            history = list(state.get("feedback_history", []))
            history.append(
                {
                    "feedback": feedback,
                    "title": title,
                    "knowledge_point": point,
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                }
            )
            state["feedback_history"] = history[-12:]
            state["processed_feedback_keys"] = processed[-20:]
            state["last_feedback"] = feedback
            state["last_action_title"] = title
            state["knowledge_point"] = point
            priority_snapshot = decision.get("priority_decision", {})
            selected_snapshot = (
                priority_snapshot.get("selected", {})
                if isinstance(priority_snapshot, dict)
                and isinstance(priority_snapshot.get("selected"), dict)
                else {}
            )
            state["decision_snapshot"] = {
                "knowledge_point": selected_snapshot.get("knowledge_point") or point,
                "source": selected_snapshot.get("source") or decision.get("source"),
                "candidate_count": priority_snapshot.get("candidate_count", 0)
                if isinstance(priority_snapshot, dict)
                else 0,
            }
            if feedback == "completed":
                state["current_index"] = int(state.get("current_index", 0) or 0) + 1
                state["mode"] = "normal"
                state["action_status"] = "advanced"
            elif feedback == "time_short":
                state["mode"] = "short"
                state["action_status"] = "reduced"
                state["available_minutes"] = min(25, max(15, int(available_minutes or 20)))
            else:
                state["mode"] = "remedial"
                state["action_status"] = "needs_support"
                state.pop("available_minutes", None)
            self.memory.save_action_state(state)

        next_action = self.decide()
        if next_action.get("day_completed"):
            completed_state = self.memory.today_action_state(course=course, plan_id=plan_id) or state
            completed_state["mode"] = "normal"
            completed_state["action_status"] = "completed"
            self.memory.save_action_state(completed_state)
            next_action["action_status"] = "completed"
            message = "今天的核心任务已经完成，Agent 已停止追加高强度任务。"
        elif duplicate:
            message = "该反馈已经记录，当前行动保持不变。"
        self._sync_plan_after_feedback(decision, feedback, next_action)
        return {"record": saved, "message": message, "next_action": next_action}

    @staticmethod
    def interpret_feedback(text: str) -> dict[str, Any]:
        """Map a short natural-language response onto the existing feedback loop."""
        raw = str(text or "").strip()
        if not raw:
            return {"recognized": False, "feedback": None, "available_minutes": None}

        normalized = re.sub(r"\s+", "", raw.lower())
        minute_match = re.search(r"(\d{1,3})\s*(?:分钟|min(?:ute)?s?)", raw, re.IGNORECASE)
        available_minutes = int(minute_match.group(1)) if minute_match else None
        difficult_markers = ("看不懂", "没看懂", "不理解", "没搞懂", "不会", "卡住", "有困难", "太难")
        time_markers = ("时间不够", "来不及", "没时间", "只能学", "只有", "先做一点", "没做完", "未完成")
        completed_markers = ("已经完成", "已完成", "做完了", "完成了", "搞定了", "做完")

        if any(marker in normalized for marker in difficult_markers):
            return {"recognized": True, "feedback": "difficult", "available_minutes": None}
        if available_minutes is not None or any(marker in normalized for marker in time_markers):
            return {
                "recognized": True,
                "feedback": "time_short",
                "available_minutes": available_minutes,
            }
        if any(marker in normalized for marker in completed_markers):
            return {"recognized": True, "feedback": "completed", "available_minutes": None}
        return {"recognized": False, "feedback": None, "available_minutes": None}

    def _active_plan(self, user_profile: dict[str, Any]) -> dict[str, Any] | None:
        record = self.memory.latest_active_plan()
        if not isinstance(record, dict):
            return None
        try:
            if date.fromisoformat(str(record.get("exam_date"))[:10]) < date.today():
                return None
        except ValueError:
            return None
        profile_courses = user_profile.get("main_courses", [])
        if isinstance(profile_courses, list) and profile_courses:
            if not any(self._same_course(record.get("course"), course) for course in profile_courses):
                return None
        return record

    def _today_plan(self, active_plan: dict[str, Any] | None) -> dict[str, Any] | None:
        if not active_plan:
            return None
        plan = active_plan.get("plan", {})
        days = plan.get("daily_plan", []) if isinstance(plan, dict) else []
        today_text = date.today().isoformat()
        exact = next((item for item in days if isinstance(item, dict) and str(item.get("date")) == today_text), None)
        if exact:
            return exact
        return next(
            (item for item in days if isinstance(item, dict) and str(item.get("date", "")) > today_text),
            None,
        )

    def _resolve_knowledge_point(
        self,
        course: str,
        today_plan: dict[str, Any] | None,
        focus: str,
        weak_points: list[dict[str, Any]],
    ) -> str:
        plan = today_plan or {}
        candidate = str(
            plan.get("knowledge_point")
            or (weak_points[0].get("knowledge_point") if weak_points else "")
            or plan.get("chapter")
            or focus
        ).strip()
        combined = f"{focus} {candidate} {plan.get('chapter', '')}"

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
        for label, markers in mappings:
            if any(marker in combined for marker in markers):
                return label

        if self._looks_like_action(candidate) and plan.get("chapter"):
            return str(plan["chapter"])
        return candidate or str(plan.get("chapter") or course)

    @staticmethod
    def _looks_like_action(text: str) -> bool:
        value = str(text or "").strip()
        return value.startswith(("完成", "学习", "复习", "重做", "训练", "练习", "整理", "回看", "进行"))

    def _reasons(
        self,
        days_left: Any,
        source: str,
        focus: str,
        weak_points: list[dict[str, Any]],
        memo_risks: dict[str, Any],
        yesterday: dict[str, Any],
    ) -> list[str]:
        reasons: list[str] = []
        if isinstance(days_left, int):
            reasons.append(f"距离考试还有 {days_left} 天，当前处于{'冲刺阶段' if days_left <= 7 else '计划推进阶段'}。")
        source_reason = {
            "memo_priority": f"昨天的学习备忘录把“{focus}”设为明日最高优先级。",
            "memo_unfinished": f"昨天记录的“{focus}”尚未完成，需要优先续做。",
            "memo_blocker": f"昨天在“{focus}”上出现具体卡点，需要先解除阻塞。",
            "repeated_unfinished": f"“{focus}”已连续多天未完成，继续积压会形成学习风险。",
            "weak_point": f"“{focus}”是当前出现频率最高的薄弱点。",
            "feedback_difficult": f"刚刚反馈“{focus}”仍有困难，先暂停推进并补基础。",
            "feedback_time_short": f"刚刚反馈学习时间不足，继续“{focus}”的轻量版本。",
            "today_plan": "该任务来自今天计划中的首个核心主题。",
            "plan_progress": "上一项行动已经完成，Agent 正按今日计划推进到下一项。",
            "day_completed": "今日核心行动已经完成，当前只保留轻量复盘。",
            "missing_plan": "当前没有有效学习计划，需要先建立考试倒计时和每日节奏。",
        }.get(source)
        if source_reason:
            reasons.append(source_reason)
        if weak_points and source != "weak_point":
            top = weak_points[0]
            reasons.append(f"记忆中心识别到薄弱点“{top.get('knowledge_point')}”累计出现 {top.get('count', 1)} 次。")
        poor_streak = int(memo_risks.get("poor_status_streak", 0) or 0)
        if poor_streak >= 2:
            reasons.append(f"最近连续 {poor_streak} 天学习状态偏低，今天已主动压缩任务量。")
        if not yesterday:
            reasons.append("昨天没有学习备忘录，完成后请记录结果以便明天继续调整。")
        return reasons[:4]

    def _steps(
        self,
        course: str,
        today_plan: dict[str, Any] | None,
        title: str,
        knowledge_point: str,
        minutes: int,
        has_plan: bool,
        mode: str,
        action_index: int,
    ) -> list[str]:
        if not has_plan:
            return ["确认当前主要课程", "填写考试日期和每日可学习时长", "生成第一版自适应学习计划"]
        if minutes <= 0:
            return []

        planned_tasks = self._plan_tasks(today_plan)
        planned_task = planned_tasks[action_index] if action_index < len(planned_tasks) else ""
        if course == "大学英语":
            return self._english_steps(title, knowledge_point, minutes, mode, planned_task)
        if course in {"高等数学", "线性代数", "概率论与数理统计"}:
            return self._math_steps(title, knowledge_point, minutes, mode, planned_task)
        if course in {"Python程序设计", "数据结构"}:
            return self._programming_steps(title, knowledge_point, minutes, mode, planned_task)
        return self._generic_steps(title, minutes, mode, planned_task)

    def _english_steps(
        self,
        title: str,
        point: str,
        minutes: int,
        mode: str,
        planned_task: str,
    ) -> list[str]:
        focus = f"{title} {point}".lower()
        if mode == "short":
            return [
                f"用 5 分钟从教材或原文中找到一处“{point}”真实语境",
                f"用 {max(5, minutes - 10)} 分钟只完成一个最小任务：划出证据、朗读例句或造 1 句话",
                "用 5 分钟记录仍不会判断的词、句子或选项，不再追加新材料",
            ]
        if mode == "remedial":
            return [
                f"回到“{point}”最小语言单位，标出词义、句子主干或原文证据",
                "对照一个教材例句逐项解释判断过程，再遮住答案重新完成一次",
                "换一个相似句或短段落做迁移，确认能说明为什么这样理解或表达",
            ]
        if any(marker in focus for marker in ("听力", "精听", "跟读")):
            return [
                f"第一遍听 2-3 分钟“{point}”材料，只记录场景、人物和主旨",
                "第二遍补记关键词与同义替换，精听最难的 2 句并核对连读",
                "跟读后用 3 句英文复述，记录一个仍未听出的表达",
            ]
        if any(marker in focus for marker in ("写作", "作文", "表达", "翻译")):
            return [
                f"围绕“{point}”列出观点、依据和一个校园场景例子",
                f"用 {max(10, minutes - 10)} 分钟完成一个短段落或 3 句中英互译",
                "按词汇准确、句式完整和衔接清晰三项检查并修改一次",
            ]
        if any(marker in focus for marker in ("词汇", "单词", "搭配", "熟词")):
            return [
                f"从教材语境中确认“{point}”相关词的常用义、发音和搭配",
                "挑 3 个目标词各读一遍原句，并各写一个与校园生活有关的新句子",
                "遮住释义做一次回忆，把反应超过 5 秒的词加入晚间复习",
            ]
        if planned_task:
            return [
                planned_task,
                "为每个判断标出原文证据或句子主干，不凭印象作答",
                "用一句话复述主旨或判断规则，并记录一个仍不稳定的语言点",
            ]
        return [
            f"精读一段与“{point}”相关的材料，先写一句主旨并划出句子主干",
            f"用 {max(10, minutes - 10)} 分钟完成证据定位或长难句拆解，逐项排除干扰",
            "不看原文复述核心信息，并记录一个需要明天继续补强的语言点",
        ]

    def _math_steps(
        self,
        title: str,
        point: str,
        minutes: int,
        mode: str,
        planned_task: str,
    ) -> list[str]:
        if mode == "short":
            return [
                f"用 5 分钟写出“{point}”的定义、适用条件和一个易错边界",
                f"用 {max(5, minutes - 10)} 分钟只完成 1 道代表题，逐步标注所用公式",
                "用 5 分钟检查符号、定义域和计算步骤，不再扩展新题",
            ]
        if mode == "remedial":
            return [
                f"回到“{point}”的定义和成立条件，写出一个正例与一个反例",
                "跟随教材例题重建第一步判断，解释为什么此处能使用该公式或方法",
                "独立完成一道基础变式，只检查第一处不确定步骤并记录原因",
            ]
        return [
            planned_task or f"梳理“{title}”的定义、公式条件和典型题入口",
            f"完成 {max(2, min(6, (minutes - 10) // 6))} 道由易到难的计算题，逐步写出依据",
            "按条件遗漏、方法选择、计算符号三类检查，并记录首个失分点",
        ]

    def _programming_steps(
        self,
        title: str,
        point: str,
        minutes: int,
        mode: str,
        planned_task: str,
    ) -> list[str]:
        if mode == "short":
            return [
                f"用 5 分钟阅读“{point}”的最小示例并预测输出",
                f"用 {max(5, minutes - 10)} 分钟完成一个最小实现，不扩展额外功能",
                "用 5 分钟运行一个正常输入和一个边界输入，记录失败位置",
            ]
        if mode == "remedial":
            return [
                f"手动跟踪“{point}”示例中的变量、分支和数据类型变化",
                "复制最小失败案例，定位第一处与预期不一致的状态",
                "修复后分别运行正常、边界和异常输入，确认问题没有转移",
            ]
        return [
            planned_task or f"独立实现“{title}”的最小可运行版本",
            "为正常、边界和异常输入各写一个测试，并定位首个失败原因",
            "完成一次小范围重构，说明时间复杂度或状态变化是否符合预期",
        ]

    def _generic_steps(
        self, title: str, minutes: int, mode: str, planned_task: str
    ) -> list[str]:
        if mode == "short":
            return [
                f"用 5 分钟确认“{title}”今天最小需要完成的部分",
                f"用 {max(5, minutes - 10)} 分钟完成一个可检查的小任务",
                "用 5 分钟记录完成结果和下一步，不再追加内容",
            ]
        if mode == "remedial":
            return [
                f"回看“{title}”的基础材料，找出第一个不理解的概念",
                "跟随一个示例完成全过程，并逐步写下判断依据",
                "独立完成一个相似练习，记录仍然卡住的位置",
            ]
        return [
            planned_task or f"阅读“{title}”的核心材料并整理三个要点",
            f"用 {max(10, minutes - 10)} 分钟完成一个具体练习或输出任务",
            "用 5 分钟复盘完成度，并记录下一次需要继续处理的内容",
        ]

    @staticmethod
    def _plan_tasks(today_plan: dict[str, Any] | None) -> list[str]:
        tasks = (today_plan or {}).get("tasks", [])
        if not isinstance(tasks, list):
            return []
        return [str(task).strip() for task in tasks if str(task).strip()]

    @staticmethod
    def _task_title(task: str) -> str:
        text = str(task or "").strip()
        if len(text) <= 34:
            return text
        for separator in ("，", "；", "。", ",", ";"):
            head = text.split(separator, 1)[0].strip()
            if 6 <= len(head) <= 34:
                return head
        return text[:32].rstrip() + "…"

    @staticmethod
    def _checkpoint_for_mode(
        course: str,
        mode: str,
        point: str,
        fallback: Any,
        day_completed: bool,
    ) -> str:
        if day_completed:
            return "今日核心任务已经完成，停止追加高强度内容，晚上只做轻量复盘。"
        if mode == "short":
            return "完成一个最小任务并留下可继续执行的下一步，不追求一次做完全部内容。"
        if mode == "remedial":
            if course == "大学英语":
                return f"能在一个新句子或短段落中说明“{point}”的判断依据。"
            if course in {"Python程序设计", "数据结构"}:
                return f"能独立运行“{point}”的最小示例，并通过一个边界测试。"
            if course in {"高等数学", "线性代数", "概率论与数理统计"}:
                return f"能说清“{point}”的适用条件，并独立完成一道基础变式。"
            return f"能独立复述“{point}”的基础逻辑并完成一个相似练习。"
        return str(fallback or "完成后能说清今天解决了什么，以及仍卡在哪里。")

    @staticmethod
    def _adjustment_notice(state: dict[str, Any], day_completed: bool) -> str:
        if day_completed:
            return "今天的核心任务已完成，Agent 已停止追加高强度任务。"
        status = str(state.get("action_status") or "")
        reduced_minutes = int(state.get("available_minutes", 20) or 20)
        return {
            "advanced": "Agent 已根据完成反馈推进到下一项任务。",
            "reduced": f"Agent 已根据时间不足反馈，将当前行动压缩为 {reduced_minutes} 分钟版本。",
            "needs_support": "Agent 已根据困难反馈暂停原任务，切换为基础补强。",
        }.get(status, "")

    def _sync_plan_after_feedback(
        self,
        decision: dict[str, Any],
        feedback: str,
        next_action: dict[str, Any],
    ) -> None:
        record = self.memory.latest_active_plan()
        if not isinstance(record, dict):
            return
        if str(record.get("id") or "") != str(decision.get("plan_id") or ""):
            return
        plan = record.get("plan")
        if not isinstance(plan, dict):
            return
        days = plan.get("daily_plan", [])
        if not isinstance(days, list):
            return
        target_date = str(decision.get("date") or date.today().isoformat())[:10]
        day_plan = next(
            (
                item
                for item in days
                if isinstance(item, dict) and str(item.get("date")) == target_date
            ),
            None,
        )
        if day_plan is None:
            return

        completed = list(day_plan.get("completed_actions", []))
        if feedback == "completed" and decision.get("title") not in completed:
            completed.append(str(decision.get("title") or "今日行动"))
        day_plan["completed_actions"] = completed
        day_plan["last_feedback"] = feedback
        day_plan["action_status"] = next_action.get("action_status")
        day_plan["current_action"] = next_action.get("title")
        day_plan["agent_adjustment"] = next_action.get("adjustment_notice")
        if feedback in {"time_short", "difficult"}:
            day_plan["agent_adjusted_tasks"] = list(next_action.get("steps") or [])
            day_plan["agent_estimated_time"] = f"{int(next_action.get('expected_minutes', 20) or 20)}分钟"
        else:
            day_plan.pop("agent_adjusted_tasks", None)
            day_plan.pop("agent_estimated_time", None)
        self.memory.update_latest_plan(plan)

    def _expected_minutes(
        self,
        daily_hours: float,
        memo_risks: dict[str, Any],
        today_plan: dict[str, Any] | None,
    ) -> int:
        plan_hours = self._number((today_plan or {}).get("duration_hours"), daily_hours)
        minutes = max(15, min(45, round(plan_hours * 60 / 3 / 5) * 5))
        if daily_hours < 1:
            minutes = min(minutes, max(15, int(daily_hours * 60)))
        if int(memo_risks.get("poor_status_streak", 0) or 0) >= 2:
            minutes = min(minutes, 25)
        return int(minutes)

    def _priority(
        self,
        days_left: Any,
        weak_points: list[dict[str, Any]],
        memo_risks: dict[str, Any],
        source: str,
    ) -> str:
        top_count = int(weak_points[0].get("count", 0)) if weak_points else 0
        if (isinstance(days_left, int) and days_left <= 7) or top_count >= 2:
            return "high"
        if memo_risks.get("repeated_unfinished_tasks") or source.startswith(("memo_", "feedback_")):
            return "high"
        return "medium" if source != "missing_plan" else "low"

    @staticmethod
    def _first(value: Any) -> str:
        if isinstance(value, list):
            return str(value[0]).strip() if value else ""
        text = str(value or "").strip()
        if not text:
            return ""
        return next((item.strip() for item in re.split(r"[\n,，、；;]+", text) if item.strip()), "")

    @staticmethod
    def _valid_focus(value: Any) -> bool:
        text = str(value or "").strip()
        if not text or len(text) > 40:
            return False
        if any(marker in text for marker in ("今日内容已记录", "系统会判断", "历史薄弱点仍集中")):
            return False
        if text.isascii() and text.isalpha() and len(text) < 4:
            return False
        return True

    def _memo_matches_course(self, memo: dict[str, Any], course: str) -> bool:
        courses = memo.get("courses", [])
        if not isinstance(courses, list) or not courses:
            return True
        return any(self._same_course(course, item) for item in courses)

    @staticmethod
    def _same_course(left: Any, right: Any) -> bool:
        first = str(left or "").strip().lower()
        second = str(right or "").strip().lower()
        return bool(first and second and (first in second or second in first))

    @staticmethod
    def _append(value: Any, item: str) -> str:
        existing = [part.strip() for part in str(value or "").splitlines() if part.strip()]
        if item not in existing:
            existing.append(item)
        return "\n".join(existing)

    @staticmethod
    def _number(value: Any, fallback: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return fallback

from __future__ import annotations

import json
from typing import Any


BASE_SYSTEM_PROMPT = """
你是“学伴 Study Agent”，一个面向大学生的主动服务型学习智能体。
你不是闲聊机器人，而是学习行为管理系统：需要结合学习备忘录、教材、考试节点和用户状态，给出可执行、可跟踪、可复盘的建议。
请始终输出严格 JSON，不要输出 Markdown。
""".strip()


PLAN_PROMPT = """
请为大学生生成学习计划。
输入信息：
{payload}

要求：
1. 按考试倒计时依次安排“基础巩固、专题突破、冲刺复盘、考前一天轻量复盘”。
2. daily_plan 必须覆盖从今天到考试前一天；每天包含 date、stage、textbook_name、chapter、knowledge_point、theme、tasks、estimated_time、duration_hours、focus_reason、proactive_hint、checkpoint、days_to_exam。
3. 每天 theme 必须唯一，tasks 至少 3 项且不能与其他日期整组重复；任务必须包含具体知识点、题量或时长，禁止只写“复习知识点、刷题、写总结”。
4. 按 daily_hours 控制题量与任务时长，优先提高学习备忘录中高频薄弱项的权重；如果 memory_context 中有 selected_textbook，必须围绕该教材 chapters 安排。
5. 考前一天不得安排大量新题，只回顾公式清单、典型失分题和易混条件。
6. 给出风险提醒和带时间、标题、内容的主动提醒建议。
7. JSON 字段必须包含：course, exam_date, days_left, textbook_name, textbook_source, textbook_chapters, plan_strategy, daily_plan, phases, adaptive_reason, risk_alerts, proactive_reminders。
""".strip()


SUMMARY_PROMPT = """
请整理大学生每日学习备忘录。
输入信息：
{payload}

要求：
1. 保留用户填写的事实，不补写未提供的信息。
2. 只辅助提炼“今日完成、今日卡点、明日重点”，不得把全部输入改写成一段重复总结。
3. 记录字段为 date, courses, learned_content, completed_tasks, unfinished_tasks, strong_points, weak_points, blockers, tomorrow_focus, tomorrow_priority, study_hours, study_status。
4. 信息不足时对应字段保持为空，不得编造。
""".strip()


def render(template: str, payload: dict[str, Any]) -> str:
    return template.format(payload=json.dumps(payload, ensure_ascii=False, indent=2))

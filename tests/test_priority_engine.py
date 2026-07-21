from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.priority_engine import LearningPriorityEngine
from study_agent.agents.today_action import TodayActionAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler
from study_agent.utils.time_tools import today


def _competition_memory(tmp_path: Path) -> JsonMemoryStore:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    profile = {
        "main_courses": ["大学英语"],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 2.0,
        "weak_points": ["长难句分析"],
    }
    memory.save_user_profile(profile)
    memory.save_learning_memo({
        "date": (today() - timedelta(days=1)).isoformat(),
        "courses": ["大学英语"],
        "completed_tasks": "完成词汇复习",
        "unfinished_tasks": "完成一篇长难句定位训练",
        "weak_points": "长难句分析",
        "blockers": "句子主干定位不稳定",
        "tomorrow_priority": "完成一篇长难句定位训练",
        "study_hours": 1.0,
        "study_status": "有些吃力",
    })
    return memory


def test_plan_action_and_reminder_share_one_priority(tmp_path: Path) -> None:
    memory = _competition_memory(tmp_path)
    plan = LearningPlanAgent(memory=memory).generate(
        "大学英语",
        (today() + timedelta(days=6)).isoformat(),
        2.0,
    )
    action = TodayActionAgent(memory=memory).decide()
    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)

    plan_point = plan["priority_decision"]["selected"]["knowledge_point"]
    action_point = action["priority_decision"]["selected"]["knowledge_point"]

    assert plan_point == "长难句分析"
    assert action_point == plan_point
    assert plan["daily_plan"][0]["knowledge_point"] == plan_point
    assert any(plan_point in card["message"] for card in (cards[0], cards[2]))


def test_difficulty_feedback_becomes_top_shared_signal(tmp_path: Path) -> None:
    memory = _competition_memory(tmp_path)
    LearningPlanAgent(memory=memory).generate(
        "大学英语",
        (today() + timedelta(days=6)).isoformat(),
        2.0,
    )
    agent = TodayActionAgent(memory=memory)
    result = agent.record_feedback(agent.decide(), "difficult")

    priority = LearningPriorityEngine(memory).decide("大学英语")

    assert priority["selected"]["source"] == "feedback_difficult"
    assert result["next_action"]["priority_decision"]["selected"]["source"] == "feedback_difficult"
    assert result["next_action"]["action_mode"] == "remedial"


def test_learning_trends_use_real_memos_and_feedback(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    yesterday = (today() - timedelta(days=1)).isoformat()
    memory.save_learning_memo({
        "date": yesterday,
        "courses": ["高等数学"],
        "completed_tasks": "完成极限基础题",
        "unfinished_tasks": "整理极限错题",
        "weak_points": "极限计算",
        "study_hours": 1.0,
        "study_status": "一般",
    })
    memory.save_learning_memo({
        "date": today().isoformat(),
        "courses": ["高等数学"],
        "completed_tasks": "完成极限专项训练",
        "unfinished_tasks": "",
        "weak_points": "极限计算",
        "study_hours": 1.5,
        "study_status": "一般",
    })
    now = datetime.now().isoformat(timespec="seconds")
    memory.save_action_state({
        "date": today().isoformat(),
        "course": "高等数学",
        "plan_id": "trend-plan",
        "feedback_history": [
            {"feedback": "time_short", "title": "极限专项", "created_at": now},
            {"feedback": "completed", "title": "极限专项", "created_at": now},
        ],
    })

    trend = memory.learning_trends(days=7)

    assert trend["completion_rate"] == 100
    assert trend["deferred_tasks"] == 1
    assert trend["agent_adjustments"] == 1
    assert trend["record_streak"] == 2
    assert trend["top_weak_point"] == "极限计算"


def test_unset_textbook_profile_never_enters_math_plan(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")

    plan = LearningPlanAgent(memory=memory).generate(
        "高等数学",
        (today() + timedelta(days=7)).isoformat(),
        2.0,
    )

    visible_text = " ".join(
        str(value)
        for day in plan["daily_plan"]
        for value in (day.get("knowledge_point"), day.get("theme"), *day.get("tasks", []))
    )
    assert "未设置" not in visible_text
    assert plan["daily_plan"][0]["knowledge_point"] == "函数与极限"


def test_old_placeholder_plan_is_repaired_without_resetting_memory(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    agent = LearningPlanAgent(memory=memory)
    stale_plan = {
        "course": "高等数学",
        "exam_date": (today() + timedelta(days=7)).isoformat(),
        "daily_plan": [{
            "date": today().isoformat(),
            "chapter": "函数与极限",
            "knowledge_point": "未设置 核心概念",
            "theme": "未设置 核心概念：题型识别",
            "tasks": ["完成“未设置 核心概念：题型识别”专项训练"],
            "focus_reason": "依据当前教材章节“未设置 核心概念”安排。",
        }],
    }

    repaired = agent.repair_placeholder_topics(stale_plan)
    day = repaired["daily_plan"][0]

    assert day["knowledge_point"] == "函数与极限"
    assert day["theme"] == "函数与极限：题型识别"
    assert "未设置" not in " ".join(day["tasks"])
    assert "函数与极限" in day["focus_reason"]

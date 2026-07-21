from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.agents.today_action import TodayActionAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler
from study_agent.utils.time_tools import today


def _memory_with_plan(tmp_path: Path) -> JsonMemoryStore:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    memory.save_user_profile({
        "main_courses": ["高等数学"],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 2.0,
        "level": "一般",
    })
    LearningPlanAgent(memory=memory).generate(
        "高等数学",
        (today() + timedelta(days=6)).isoformat(),
        2.0,
    )
    return memory


def _memory_with_course_plan(tmp_path: Path, course: str) -> JsonMemoryStore:
    memory = JsonMemoryStore(tmp_path / f"{course}.json")
    profile = {
        "main_courses": [course],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 2.0,
        "level": "一般",
    }
    memory.save_user_profile(profile)
    LearningPlanAgent(memory=memory).generate(
        course,
        profile["exam_date"],
        2.0,
        user_profile=profile,
    )
    return memory


def test_yesterday_priority_becomes_today_action(tmp_path: Path) -> None:
    memory = _memory_with_plan(tmp_path)
    LearningSummaryAgent(memory=memory).save_memo({
        "date": (today() - timedelta(days=1)).isoformat(),
        "courses": ["高等数学"],
        "unfinished_tasks": "完成极限基础题",
        "weak_points": "极限计算",
        "tomorrow_priority": "完成极限专项训练",
        "study_hours": 1.0,
        "study_status": "有些吃力",
    })

    decision = TodayActionAgent(memory=memory).decide()

    assert decision["title"] == "完成极限专项训练"
    assert decision["source"] == "memo_priority"
    assert decision["priority"] == "high"
    assert decision["has_plan"] is True
    assert any("明日最高优先级" in reason for reason in decision["reasons"])


def test_time_short_feedback_enters_memo(tmp_path: Path) -> None:
    memory = _memory_with_plan(tmp_path)
    agent = TodayActionAgent(memory=memory)
    decision = agent.decide()

    result = agent.record_feedback(decision, "time_short")
    memo = result["record"]

    assert decision["title"] in memo["unfinished_tasks"]
    assert memo["tomorrow_priority"] == decision["title"]
    assert memo["study_status"] == "有些吃力"
    assert result["next_action"]["action_mode"] == "short"
    assert 15 <= result["next_action"]["expected_minutes"] <= 25
    latest = memory.latest_active_plan()
    assert latest is not None
    today_plan = latest["plan"]["daily_plan"][0]
    assert today_plan["agent_adjusted_tasks"] == result["next_action"]["steps"]
    assert today_plan["action_status"] == "reduced"


def test_completed_feedback_is_not_duplicated(tmp_path: Path) -> None:
    memory = _memory_with_plan(tmp_path)
    agent = TodayActionAgent(memory=memory)
    decision = agent.decide()

    agent.record_feedback(decision, "completed")
    result = agent.record_feedback(decision, "completed")

    lines = result["record"]["completed_tasks"].splitlines()
    assert lines.count(decision["title"]) == 1


def test_completed_feedback_advances_to_next_action(tmp_path: Path) -> None:
    memory = _memory_with_plan(tmp_path)
    agent = TodayActionAgent(memory=memory)
    first = agent.decide()

    result = agent.record_feedback(first, "completed")
    second = result["next_action"]

    assert second["action_index"] == 1
    assert second["title"] != first["title"]
    assert second["action_status"] == "advanced"
    assert "推进到下一项" in second["adjustment_notice"]


def test_finishing_all_actions_stops_later_high_intensity_reminders(tmp_path: Path) -> None:
    memory = _memory_with_course_plan(tmp_path, "大学英语")
    agent = TodayActionAgent(memory=memory)

    decision = agent.decide()
    for _ in range(3):
        decision = agent.record_feedback(decision, "completed")["next_action"]

    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)

    assert decision["day_completed"] is True
    assert memory.today_action_state(course="大学英语")["action_status"] == "completed"
    assert cards[0]["priority"] == "low"
    assert cards[2]["priority"] == "low"
    assert "不追加高强度任务" in cards[0]["suggested_action"]


def test_difficult_feedback_switches_to_course_remedial_action(tmp_path: Path) -> None:
    memory = _memory_with_course_plan(tmp_path, "大学英语")
    agent = TodayActionAgent(memory=memory)
    first = agent.decide()

    result = agent.record_feedback(first, "difficult")
    next_action = result["next_action"]

    assert next_action["action_mode"] == "remedial"
    assert next_action["action_status"] == "needs_support"
    assert "基础补强" in next_action["title"]
    assert any(term in " ".join(next_action["steps"]) for term in ("语言", "句子", "原文证据"))
    assert not any(term in " ".join(next_action["steps"]) for term in ("公式", "计算题"))
    assert next_action["knowledge_point"] in result["record"]["weak_points"]


def test_today_action_steps_are_course_specific(tmp_path: Path) -> None:
    english = TodayActionAgent(memory=_memory_with_course_plan(tmp_path, "大学英语")).decide()
    math = TodayActionAgent(memory=_memory_with_course_plan(tmp_path, "高等数学")).decide()
    python = TodayActionAgent(memory=_memory_with_course_plan(tmp_path, "Python程序设计")).decide()

    english_text = " ".join(english["steps"])
    math_text = " ".join(math["steps"])
    python_text = " ".join(python["steps"])

    assert any(term in english_text for term in ("语境", "原文证据", "句子主干", "复述"))
    assert not any(term in english_text for term in ("公式", "计算题", "定义域"))
    assert any(term in math_text for term in ("定义", "条件", "计算"))
    assert any(term in python_text for term in ("实现", "测试", "边界", "调试"))


def test_plan_from_another_profile_course_is_ignored(tmp_path: Path) -> None:
    memory = _memory_with_plan(tmp_path)
    memory.save_user_profile({
        "main_courses": ["大学英语"],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 1.5,
    })

    decision = TodayActionAgent(memory=memory).decide()

    assert decision["course"] == "大学英语"
    assert decision["has_plan"] is False
    assert decision["source"] == "missing_plan"


def test_natural_feedback_drives_existing_action_loop(tmp_path: Path) -> None:
    memory = _memory_with_course_plan(tmp_path, "大学英语")
    agent = TodayActionAgent(memory=memory)

    short = agent.interpret_feedback("我今天只有 20 分钟")
    difficult = agent.interpret_feedback("这个地方还是看不懂")
    completed = agent.interpret_feedback("已经完成")

    assert short == {"recognized": True, "feedback": "time_short", "available_minutes": 20}
    assert difficult["feedback"] == "difficult"
    assert completed["feedback"] == "completed"

    result = agent.record_feedback(agent.decide(), short["feedback"], short["available_minutes"])
    assert result["next_action"]["expected_minutes"] == 20
    assert result["next_action"]["action_mode"] == "short"


def test_action_title_is_not_reused_as_english_knowledge_point(tmp_path: Path) -> None:
    memory = _memory_with_course_plan(tmp_path, "大学英语")
    LearningSummaryAgent(memory=memory).save_memo({
        "date": (today() - timedelta(days=1)).isoformat(),
        "courses": ["大学英语"],
        "unfinished_tasks": "完成一篇阅读定位训练",
        "tomorrow_priority": "完成一篇阅读定位训练",
        "study_hours": 1.0,
        "study_status": "一般",
    })

    decision = TodayActionAgent(memory=memory).decide()
    result = TodayActionAgent(memory=memory).record_feedback(decision, "time_short", 20)
    adjusted = result["next_action"]

    assert decision["title"] == "完成一篇阅读定位训练"
    assert decision["knowledge_point"] == "阅读理解"
    assert "完成一篇阅读定位训练”真实语境" not in " ".join(adjusted["steps"])

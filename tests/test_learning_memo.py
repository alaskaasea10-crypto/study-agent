from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler
from study_agent.utils.time_tools import today


def memo_payload(day_offset: int = 0, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "date": (today() + timedelta(days=day_offset)).isoformat(),
        "courses": ["大学英语"],
        "learned_content": "复习定语从句并完成关系词练习",
        "completed_tasks": "完成定语从句练习 8 题",
        "unfinished_tasks": "整理关系词判断表",
        "strong_points": "能够识别先行词",
        "weak_points": "定语从句关系词选择",
        "blockers": "where 和 which 的成分判断仍不稳定",
        "tomorrow_focus": "复习关系代词与关系副词",
        "tomorrow_priority": "重做 where 与 which 专项题",
        "study_hours": 2.0,
        "study_status": "一般",
    }
    payload.update(overrides)
    return payload


def test_memo_save_edit_delete_and_brief(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    agent = LearningSummaryAgent(memory=memory)

    saved = agent.save_memo(memo_payload())
    record = saved["record"]

    assert record["courses"] == ["大学英语"]
    assert saved["brief"] == {
        "today_completed": "完成定语从句练习 8 题",
        "today_blocker": "where 和 which 的成分判断仍不稳定",
        "tomorrow_focus": "重做 where 与 which 专项题",
    }
    edited = agent.save_memo(
        memo_payload(completed_tasks="完成定语从句练习 12 题"),
        record_id=record["id"],
    )["record"]
    assert edited["id"] == record["id"]
    assert edited["completed_tasks"] == "完成定语从句练习 12 题"
    assert len(memory.learning_memos()) == 1
    assert agent.delete_memo(record["id"]) is True
    assert memory.learning_memos() == []


def test_reset_learning_memory_keeps_profile_and_textbook(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    profile = {"grade": "大二", "main_courses": ["大学英语"]}
    textbook = {
        "course": "大学英语",
        "textbook_name": "新视野大学英语",
        "chapters": ["词汇", "语法"],
    }
    memory.save_user_profile(profile)
    memory.save_selected_textbook(textbook)
    LearningSummaryAgent(memory=memory).save_memo(memo_payload())
    LearningPlanAgent(memory=memory).generate(
        "大学英语", (today() + timedelta(days=5)).isoformat(), 2.0
    )
    memory.save_scheduler_event({"title": "测试提醒"})
    memory.save_today_task({"task": "测试任务"})
    memory.add_vocabulary({
        "word": "acknowledge",
        "phonetic": "/əkˈnɒlɪdʒ/",
        "definitions": [{"definition": "to accept that something is true"}],
        "source": "DictionaryAPI.dev",
    })

    cleared = memory.reset_learning_memory()
    data = memory.load()

    assert cleared["learning_memos"] == 1
    assert cleared["plans"] == 1
    assert cleared["scheduler_events"] == 1
    assert cleared["today_tasks"] == 1
    assert cleared["vocabulary_memory"] == 1
    assert all(data[key] == [] for key in (
        "study_records",
        "learning_memos",
        "plans",
        "scheduler_events",
        "today_tasks",
        "vocabulary_memory",
    ))
    assert memory.user_profile() == profile
    assert memory.selected_textbook() == textbook


def test_weak_points_and_repeated_unfinished_tasks_enter_memory(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    agent = LearningSummaryAgent(memory=memory)
    repeated_task = "整理关系词判断表"
    agent.save_memo(memo_payload(-1, unfinished_tasks=repeated_task))
    agent.save_memo(memo_payload(0, unfinished_tasks=repeated_task))

    weak_points = memory.weak_points()
    risks = memory.memo_risks()

    assert weak_points[0]["knowledge_point"] == "定语从句关系词选择"
    assert weak_points[0]["count"] == 2
    assert "学习备忘录" in weak_points[0]["source"]
    assert risks["recent_blockers"] == ["where 和 which 的成分判断仍不稳定"]
    assert risks["tomorrow_todos"][0] == "重做 where 与 which 专项题"
    assert "复习关系代词与关系副词" in risks["tomorrow_todos"]
    assert risks["repeated_unfinished_tasks"] == [{"task": repeated_task, "days": 2}]


def test_yesterday_memo_drives_first_plan_focus_reason(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    LearningSummaryAgent(memory=memory).save_memo(memo_payload(-1))

    plan = LearningPlanAgent(memory=memory).generate(
        "大学英语",
        (today() + timedelta(days=5)).isoformat(),
        2.0,
    )
    first = plan["daily_plan"][0]

    assert first["knowledge_point"] == "关系词选择"
    assert first["focus_reason"] == "昨天的学习备忘录把“关系词选择”设为明日最高优先级，因此今天先完成该内容。"


def test_scheduler_uses_memo_without_repeating_evening_prompt(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    scheduler = ProactiveScheduler(memory=memory)

    before = scheduler.generate_cards(simulate=True)
    assert "记录今天学了什么" in before[4]["message"]

    LearningSummaryAgent(memory=memory).save_memo(memo_payload())
    after = scheduler.generate_cards(simulate=True)
    assert "已经记录" in after[4]["message"]
    assert "不会重复提醒" in after[4]["message"]
    assert "保存今日学习备忘录" != after[4]["suggested_action"]


def test_unfinished_morning_reminder_and_poor_status_reduce_load(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    agent = LearningSummaryAgent(memory=memory)
    agent.save_memo(memo_payload(-1, study_status="状态较差"))
    agent.save_memo(memo_payload(0, study_status="有些吃力"))

    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)
    assert "昨天未完成“整理关系词判断表”" in cards[0]["message"]
    assert "主动减少任务量" in cards[0]["message"]
    assert "不追加新任务" in cards[2]["message"]

    plan = LearningPlanAgent(memory=memory).generate(
        "大学英语", (today() + timedelta(days=4)).isoformat(), 2.0
    )
    assert plan["daily_plan"][0]["duration_hours"] == 1.4
    assert "降低约 30%" in plan["risk_alerts"][0]

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.agents.today_action import TodayActionAgent
from study_agent.memory.models import StudyRecord
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler
from study_agent.textbook.textbook_agent import TextbookAgent
from study_agent.utils.time_tools import today


def test_core_agents_run(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")

    exam_date = (today() + timedelta(days=7)).isoformat()
    plan = LearningPlanAgent(memory=memory).generate("高等数学", exam_date, 2)
    assert plan["daily_plan"]

    memo = LearningSummaryAgent(memory=memory).save_memo({
        "date": today().isoformat(),
        "courses": ["高等数学"],
        "learned_content": "复习极限并完成 10 道题。",
        "completed_tasks": "完成极限基础题 10 道",
        "weak_points": "等价无穷小替换条件",
        "tomorrow_priority": "重做等价无穷小代表题",
        "study_hours": 2,
        "study_status": "一般",
    })
    assert memo["record"]["completed_tasks"] == "完成极限基础题 10 道"
    assert memo["brief"]["tomorrow_focus"] == "重做等价无穷小代表题"

    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)
    assert cards


def test_plan_is_progressive_unique_and_memory_aware(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    summary_agent = LearningSummaryAgent(memory=memory)
    for offset in (-3, -2, -1):
        summary_agent.save_memo({
            "date": (today() + timedelta(days=offset)).isoformat(),
            "courses": ["高等数学"],
            "weak_points": "极限计算",
            "blockers": "等价无穷小替换条件",
            "study_hours": 1.5,
            "study_status": "一般",
        })
    memory.save_study_record(
        StudyRecord(
            content="复习导数应用",
            summary="基础计算已完成",
            problems=["中值定理的使用条件不熟"],
            tomorrow_suggestions=["重做中值定理题"],
        )
    )

    exam_date = (today() + timedelta(days=14)).isoformat()
    plan = LearningPlanAgent(memory=memory).generate("高等数学", exam_date, 1.5)
    days = plan["daily_plan"]

    assert len(days) == 14
    assert len({day["theme"] for day in days}) == len(days)
    assert len({tuple(day["tasks"]) for day in days}) == len(days)
    assert all(len(day["tasks"]) >= 3 for day in days)
    assert days[0]["stage"] == "基础巩固"
    assert days[-1]["stage"] == "轻量复盘"
    assert "不再扩展新题" in " ".join(days[-1]["tasks"])
    assert sum("极限计算" in day["theme"] for day in days) >= 3
    assert any("中值定理的使用条件不熟" in day["theme"] for day in days)
    assert any("学习备忘录" in day["focus_reason"] for day in days)
    assert all(day["proactive_hint"] for day in days)
    assert plan["proactive_reminders"]
    assert all(day["duration_hours"] == 1.5 for day in days)


def test_short_plan_reduces_new_content(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    exam_date = (today() + timedelta(days=3)).isoformat()

    plan = LearningPlanAgent(memory=memory).generate("线性代数", exam_date, 0.5)

    assert [day["stage"] for day in plan["daily_plan"]][-1] == "轻量复盘"
    assert any("不足 7 天" in alert for alert in plan["risk_alerts"])
    assert any("少于 1 小时" in alert for alert in plan["risk_alerts"])
    assert plan["daily_plan"][0]["stage"] in {"专题突破", "冲刺复盘"}


def test_profile_and_dynamic_reminders(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    summary_agent = LearningSummaryAgent(memory=memory)
    for offset in (-1, 0):
        summary_agent.save_memo({
            "date": (today() + timedelta(days=offset)).isoformat(),
            "courses": ["高等数学"],
            "weak_points": "极限计算",
            "blockers": "等价无穷小替换条件",
            "study_hours": 2,
            "study_status": "状态较差",
        })
    exam_date = (today() + timedelta(days=5)).isoformat()
    LearningPlanAgent(memory=memory).generate("高等数学", exam_date, 2)

    profile = memory.learning_profile()
    suggestions = memory.personalized_suggestions()
    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)

    assert profile["current_course"] == "高等数学"
    assert profile["top_weak_points"][0]["knowledge_point"] == "极限计算"
    assert profile["risk_level"] == "高"
    assert len(suggestions) == 3
    assert [card["title"] for card in cards] == [
        "早上学习启动",
        "午餐与午休",
        "下午专注学习",
        "晚餐与休息",
        "晚上总结复盘",
    ]
    required = {
        "trigger",
        "title",
        "message",
        "suggested_action",
        "priority",
        "related_memory",
        "time_label",
        "triggered_by",
        "scheduled_for",
        "action_status",
    }
    assert all(required.issubset(card) for card in cards)
    assert all(card["priority"] in {"high", "medium", "low"} for card in cards)
    assert [card["time_label"] for card in cards] == [
        "早上 08:00-11:30",
        "午餐 11:30-13:30",
        "下午 14:00-17:30",
        "晚餐 17:30-19:00",
        "晚上 19:00-22:00",
    ]
    assert cards[1]["priority"] == "low"
    assert cards[3]["priority"] == "low"


def test_scheduler_deduplicates_daily_timeline_events(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    memory.save_user_profile({
        "main_courses": ["大学英语"],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 2.0,
    })
    LearningPlanAgent(memory=memory).generate(
        "大学英语",
        (today() + timedelta(days=6)).isoformat(),
        2.0,
    )
    scheduler = ProactiveScheduler(memory=memory)

    first = scheduler.generate_cards(simulate=True)
    second = scheduler.generate_cards(simulate=True)
    stored = memory.load()["scheduler_events"]

    assert len(first) == 5
    assert len(second) == 5
    assert len(stored) == 5
    assert all(card["triggered_by"] == "demo_timeline" for card in second)


def test_scheduler_reflects_reduced_today_action(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    profile = {
        "main_courses": ["大学英语"],
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "daily_hours": 2.0,
    }
    memory.save_user_profile(profile)
    LearningPlanAgent(memory=memory).generate(
        "大学英语",
        profile["exam_date"],
        2.0,
        user_profile=profile,
    )
    action_agent = TodayActionAgent(memory=memory)
    action_agent.record_feedback(action_agent.decide(), "time_short")

    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)

    assert cards[0]["action_status"] == "reduced"
    assert "15-25 分钟" in cards[0]["suggested_action"]
    assert cards[2]["priority"] == "medium"


def test_competition_demo_memory_prioritizes_long_sentences(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    summary_agent = LearningSummaryAgent(memory=memory)
    profile = {
        "grade": "大二",
        "main_courses": ["大学英语"],
        "learning_goal": "期末复习",
        "level": "一般",
        "daily_hours": 2.0,
        "exam_date": (today() + timedelta(days=6)).isoformat(),
        "weak_points": ["长难句定位不稳定"],
    }
    memory.save_user_profile(profile)
    for offset, unfinished in ((-2, "长难句定位训练"), (-1, "完成一篇阅读定位训练")):
        summary_agent.save_memo({
            "date": (today() + timedelta(days=offset)).isoformat(),
            "courses": ["大学英语"],
            "unfinished_tasks": unfinished,
            "weak_points": "长难句定位不稳定",
            "blockers": "句子主干和修饰成分定位较慢",
            "tomorrow_focus": "长难句定位训练",
            "tomorrow_priority": "完成一篇阅读定位训练",
            "study_hours": 1.5,
            "study_status": "有些吃力",
        })

    plan = LearningPlanAgent(memory=memory).generate(
        "大学英语",
        profile["exam_date"],
        2.0,
        user_profile=profile,
    )
    first_two_days = " ".join(
        [day["theme"] for day in plan["daily_plan"][:2]]
        + [task for day in plan["daily_plan"][:2] for task in day["tasks"]]
    )

    assert "长难句" in first_two_days
    assert "学习备忘录" in plan["daily_plan"][0]["focus_reason"]


def test_textbook_center_drives_plan(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    textbook_agent = TextbookAgent(memory=memory)
    recommendations = textbook_agent.recommend_textbooks("大学英语", "期末复习", "薄弱", today().isoformat())

    assert recommendations
    memory.save_selected_textbook(recommendations[0])

    exam_date = (today() + timedelta(days=6)).isoformat()
    plan = LearningPlanAgent(memory=memory).generate("大学英语", exam_date, 1.5)
    first_day = plan["daily_plan"][0]

    assert plan["textbook_name"] == recommendations[0]["textbook_name"]
    assert first_day["textbook_name"] == recommendations[0]["textbook_name"]
    assert first_day["chapter"] in recommendations[0]["chapters"]
    assert "高等数学" not in " ".join(day["theme"] for day in plan["daily_plan"])
    plan_text = " ".join(
        [day["theme"] for day in plan["daily_plan"]]
        + [task for day in plan["daily_plan"] for task in day["tasks"]]
        + [phase["strategy"] for phase in plan["phases"]]
    )
    assert not any(term in plan_text for term in ("公式", "求导", "积分", "矩阵", "行列式"))
    assert len({tuple(day["tasks"]) for day in plan["daily_plan"]}) == len(plan["daily_plan"])
    assert any(term in plan_text for term in ("语境", "搭配", "例句"))
    assert any(term in plan_text for term in ("原文证据", "证据句", "错误选项"))


def test_english_plan_rotates_language_skills(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    exam_date = (today() + timedelta(days=12)).isoformat()

    plan = LearningPlanAgent(memory=memory).generate("大学英语", exam_date, 2)
    plan_text = " ".join(task for day in plan["daily_plan"] for task in day["tasks"])

    assert len({day["theme"] for day in plan["daily_plan"]}) == len(plan["daily_plan"])
    assert len({tuple(day["tasks"]) for day in plan["daily_plan"]}) == len(plan["daily_plan"])
    assert all(len(day["tasks"]) >= 3 for day in plan["daily_plan"])
    assert any(term in plan_text for term in ("上下文", "语境", "搭配"))
    assert any(term in plan_text for term in ("主旨", "证据句", "定位词"))
    assert any(term in plan_text for term in ("音频", "听力", "精听", "跟读"))
    assert any(term in plan_text for term in ("提纲", "段落", "写作"))
    assert all(day["tasks"][0].startswith("训练方式：") for day in plan["daily_plan"])
    assert all("任务产出：" in day["tasks"][-1] for day in plan["daily_plan"])
    assert len({day["checkpoint"] for day in plan["daily_plan"][:5]}) > 1


def test_english_chapter_matching_uses_learning_semantics(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    agent = TextbookAgent(memory=memory)
    textbook = agent.default_textbook("大学英语")

    assert agent.match_chapter("大学英语", "句子主干和修饰成分定位较慢", textbook) == "长难句分析"
    assert agent.match_chapter("大学英语", "完成一篇阅读定位训练", textbook) == "阅读理解"


def test_english_countdown_suggestion_has_no_math_language(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    profile = {
        "main_courses": ["大学英语"],
        "exam_date": (today() + timedelta(days=5)).isoformat(),
        "daily_hours": 2.0,
    }
    memory.save_user_profile(profile)
    LearningPlanAgent(memory=memory).generate("大学英语", profile["exam_date"], 2.0, user_profile=profile)

    suggestions = " ".join(memory.personalized_suggestions())

    assert "公式" not in suggestions
    assert "关键表达" in suggestions


def test_user_can_persist_daily_plan_edits(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    exam_date = (today() + timedelta(days=5)).isoformat()
    plan = LearningPlanAgent(memory=memory).generate("大学英语", exam_date, 1.5)

    plan["daily_plan"][0].update({
        "theme": "用户自定义阅读训练",
        "tasks": ["精读一篇短文", "整理五个表达", "完成一段复述"],
        "duration_hours": 1.0,
        "estimated_time": "1小时",
        "user_edited": True,
    })

    assert memory.update_latest_plan(plan) is True
    latest = memory.latest_active_plan()
    assert latest is not None
    assert latest["plan"]["daily_plan"][0]["theme"] == "用户自定义阅读训练"
    assert latest["plan"]["daily_plan"][0]["tasks"] == [
        "精读一篇短文",
        "整理五个表达",
        "完成一段复述",
    ]

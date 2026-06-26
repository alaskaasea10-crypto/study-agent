from __future__ import annotations

from pathlib import Path

from study_agent.agents.mistake_analyzer import MistakeAnalysisAgent
from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler


def test_core_agents_run(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")

    mistake = MistakeAnalysisAgent(memory=memory).analyze(
        "知识点：极限。等价无穷小公式套错，计算符号错误。",
        "高等数学",
    )
    assert mistake["error_type"]

    plan = LearningPlanAgent(memory=memory).generate("高等数学", "2026-07-10", 2)
    assert plan["daily_plan"]

    summary = LearningSummaryAgent(memory=memory).summarize("复习极限并完成 10 道题。")
    assert summary["tomorrow_suggestions"]

    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)
    assert cards


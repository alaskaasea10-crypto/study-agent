from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from study_agent.agents.mistake_analyzer import MistakeAnalysisAgent
from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler


def main() -> None:
    with TemporaryDirectory() as tmp_dir:
        memory = JsonMemoryStore(Path(tmp_dir) / "memory.json")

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

    print("Smoke check passed: Study Agent core workflow is runnable.")


if __name__ == "__main__":
    main()

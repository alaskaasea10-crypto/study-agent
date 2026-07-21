from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from datetime import date, timedelta

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler


def main() -> None:
    with TemporaryDirectory() as tmp_dir:
        memory = JsonMemoryStore(Path(tmp_dir) / "memory.json")

        exam_date = (date.today() + timedelta(days=7)).isoformat()
        plan = LearningPlanAgent(memory=memory).generate("高等数学", exam_date, 2)
        assert plan["daily_plan"]

        summary = LearningSummaryAgent(memory=memory).summarize("复习极限并完成 10 道题。")
        assert summary["summary"]
        assert summary["record"]["learned_content"]

        cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)
        assert cards

    print("Smoke check passed: Study Agent core workflow is runnable.")


if __name__ == "__main__":
    main()

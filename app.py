from __future__ import annotations

import html
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


st.set_page_config(page_title="学伴 Study Agent", page_icon="Study", layout="wide")


COURSE_OPTIONS = ["高等数学", "大学英语", "Python程序设计", "线性代数", "概率论与数理统计"]
GOAL_OPTIONS = ["期末复习", "考研复习", "补基础", "自学提升"]
LEVEL_OPTIONS = ["薄弱", "一般", "较好"]
REMINDER_TIMELINE_VERSION = "study_timeline_2026_07"
GRADE_OPTIONS = ["大一", "大二", "大三", "大四", "研究生", "其他"]
MAJOR_OPTIONS = ["计算机 / 人工智能", "数据科学 / 大数据", "数学 / 统计", "经管 / 金融", "外语", "理工科通用", "其他"]
PROFILE_COURSE_OPTIONS = ["高等数学", "线性代数", "概率论与数理统计", "大学英语", "Python程序设计", "数据结构", "机器学习", "其他"]
PROFILE_GOAL_OPTIONS = ["期末复习", "考研准备", "补基础", "自学提升", "比赛/项目学习", "其他"]
STUDY_PREFERENCE_OPTIONS = ["早上效率高", "下午效率高", "晚上效率高", "时间不固定"]
FIELD_LABELS = {
    "knowledge_point": "知识点",
    "count": "出现次数",
    "source": "来源",
    "action_status": "行动状态",
    "last_feedback": "最近反馈",
    "task": "任务",
    "days": "连续天数",
    "course": "课程",
    "date": "日期",
    "word": "单词",
    "title": "标题",
    "message": "内容",
}
VALUE_LABELS = {
    "pending": "待执行",
    "advanced": "已推进",
    "reduced": "已缩短",
    "needs_support": "基础补强中",
    "completed": "已完成",
    "time_short": "时间不够",
    "difficult": "仍有困难",
    "local_catalog": "本地教材目录",
    "open_library_metadata": "开放图书馆元数据",
    "user_uploaded_outline": "用户上传目录",
}


def safe_text(value: Any, fallback: str = "暂无") -> str:
    if value is None:
        return fallback
    if isinstance(value, (list, dict)):
        return fallback
    text = str(value).strip()
    return text or fallback


def clean_textbook_reason(value: Any) -> str:
    text = str(value or "").strip()
    blocked = ("今日内容已记录", "系统会判断", "历史薄弱点仍集中")
    parts = [
        part.strip()
        for part in text.replace("！", "。").replace("？", "。").split("。")
        if part.strip() and not any(marker in part for marker in blocked)
    ]
    return "。".join(parts) + ("。" if parts else "")


def item_text(value: Any) -> str:
    if isinstance(value, dict):
        return "；".join(
            f"{FIELD_LABELS.get(str(key), str(key).replace('_', ' '))}：{item_text(item)}"
            for key, item in value.items()
        )
    if isinstance(value, list):
        return "；".join(item_text(item) for item in value)
    text = safe_text(value)
    return VALUE_LABELS.get(text, text)


def items(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [item_text(item) for item in value]
    if isinstance(value, dict):
        return [f"{key}：{item_text(item)}" for key, item in value.items()]
    return [safe_text(value)]


def esc(value: Any) -> str:
    return html.escape(safe_text(value))


def display_time(value: Any) -> str:
    text = safe_text(value).replace("T", " ")
    return text[:16] if len(text) >= 16 else text


def display_source(value: Any) -> str:
    source = safe_text(value, "本地教材目录")
    return {
        "local_catalog": "本地教材目录",
        "open_library_metadata": "开放图书馆元数据",
        "user_uploaded_outline": "用户上传目录",
        "Open Library": "开放图书馆",
        "local": "本地数据",
        "online": "在线数据",
        "hybrid": "在线与本地合并",
        "fallback": "备用数据",
    }.get(source, source.replace("_", " "))


def markdown_text(value: Any, fallback: str = "暂无") -> str:
    """Escape dynamic values before placing them in native Markdown widgets."""
    return html.escape(safe_text(value, fallback)).replace("\n", "  \n")


def list_html(values: list[str]) -> str:
    if not values:
        return '<p class="muted">暂无内容</p>'
    return "<ul>" + "".join(f"<li>{html.escape(value)}</li>" for value in values) + "</ul>"


def split_weak_points(text: str) -> list[str]:
    normalized = text.replace("，", ",").replace("、", ",").replace("；", ",").replace(";", ",")
    parts: list[str] = []
    for item in normalized.replace("\n", ",").split(","):
        for token in item.split():
            value = token.strip()
            if value and value not in parts:
                parts.append(value)
    return parts


def default_user_profile() -> dict[str, Any]:
    return {
        "grade": "大二",
        "major_direction": "数据科学 / 大数据",
        "main_courses": ["高等数学"],
        "learning_goal": "期末复习",
        "level": "一般",
        "daily_hours": 2.0,
        "exam_date": "",
        "weak_points": [],
        "study_preference": "时间不固定",
        "proactive_enabled": True,
    }


def get_user_profile(memory: Any | None = None) -> dict[str, Any]:
    profile = st.session_state.get("user_profile")
    if not isinstance(profile, dict) and memory is not None:
        try:
            profile = memory.user_profile()
        except Exception:
            profile = None
    result = default_user_profile()
    if isinstance(profile, dict):
        result.update({key: value for key, value in profile.items() if value is not None})
    return result


def save_user_profile(profile: dict[str, Any], memory: Any | None = None) -> None:
    st.session_state["user_profile"] = profile
    st.session_state["user_profile_initialized"] = True
    st.session_state["cards_version"] = ""
    if memory is not None:
        try:
            memory.save_user_profile(profile)
        except Exception:
            st.info("学习画像已保存到当前会话，本地记忆暂时未能同步。")


def safe_rerun() -> None:
    if hasattr(st, "rerun"):
        st.rerun()
    else:
        st.experimental_rerun()


def reset_user_profile() -> None:
    st.session_state["user_profile_initialized"] = False
    safe_rerun()


def sync_current_page(source_key: str) -> None:
    value = st.session_state.get(source_key)
    if value:
        st.session_state["current_page"] = value


def clear_learning_memory_ui_state() -> None:
    transient_keys = {
        "plan_result",
        "editing_memo_id",
        "show_memo_history",
        "today_action_flash",
    }
    for key in list(st.session_state):
        if key in transient_keys or key.startswith("memo_") or key.startswith("plan_edit_"):
            st.session_state.pop(key, None)
    st.session_state["cards"] = []
    st.session_state["cards_version"] = REMINDER_TIMELINE_VERSION


def reset_competition_demo(modules: dict[str, Any]) -> None:
    """Seed one deterministic closed-loop scenario for the preliminary demo."""
    memory = modules["memory"]
    summary_agent = modules["summary_agent"]
    planner = modules["planner"]
    textbook_agent = modules["textbook_agent"]

    memory.reset_learning_memory()
    demo_exam = date.today() + timedelta(days=6)
    profile = {
        "grade": "大二",
        "major_direction": "数据科学 / 大数据",
        "main_courses": ["大学英语"],
        "learning_goal": "期末复习",
        "level": "一般",
        "daily_hours": 2.0,
        "exam_date": demo_exam.isoformat(),
        "weak_points": ["长难句定位不稳定"],
        "study_preference": "下午效率高",
        "proactive_enabled": True,
    }
    memory.save_user_profile(profile)
    textbook = textbook_agent.default_textbook("大学英语")
    memory.save_selected_textbook(textbook)

    for offset, unfinished in ((2, "长难句定位训练"), (1, "完成一篇阅读定位训练")):
        summary_agent.save_memo(
            {
                "date": (date.today() - timedelta(days=offset)).isoformat(),
                "courses": ["大学英语"],
                "completed_tasks": "完成教材阅读精读与词汇复习",
                "unfinished_tasks": unfinished,
                "weak_points": "长难句定位不稳定",
                "blockers": "句子主干和修饰成分定位较慢",
                "tomorrow_focus": "长难句定位训练",
                "tomorrow_priority": "完成一篇阅读定位训练",
                "study_hours": 1.5,
                "study_status": "有些吃力",
            }
        )

    plan = planner.generate(
        "大学英语",
        demo_exam.isoformat(),
        2.0,
        user_profile=profile,
    )
    clear_learning_memory_ui_state()
    st.session_state["user_profile"] = profile
    st.session_state["user_profile_initialized"] = True
    st.session_state["selected_textbook"] = textbook
    st.session_state["plan_result"] = plan
    st.session_state["current_page"] = "今日行动"
    st.session_state["cards"] = []
    st.session_state["cards_version"] = ""
    st.session_state["competition_demo_flash"] = "数据已重置，可以从今日行动重新开始。"


def primary_course(profile: dict[str, Any] | None = None) -> str:
    profile = profile or get_user_profile()
    courses = profile.get("main_courses", [])
    if isinstance(courses, list) and courses:
        for course in courses:
            if course in COURSE_OPTIONS:
                return str(course)
        return str(courses[0])
    return "高等数学"


def profile_suggestions(profile: dict[str, Any]) -> list[str]:
    courses = "与 ".join(items(profile.get("main_courses"))[:2]) or "当前课程"
    weak_points = items(profile.get("weak_points"))
    suggestions = [
        f"你当前是{safe_text(profile.get('grade'))}，方向为{safe_text(profile.get('major_direction'))}，建议重点保持{courses}的连续学习。",
        (
            f"你的薄弱点包含{ '、'.join(weak_points[:3]) }，建议未来 3 天优先安排相关专项复习。"
            if weak_points
            else "你还没有填写薄弱点，建议先补充 1-2 个卡点，计划会更精准。"
        ),
        f"你设置的每日学习时间为 {safe_text(profile.get('daily_hours'))} 小时，计划应控制在 2-3 个核心任务内，避免过载。",
    ]
    return suggestions


def optional_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def session_memory_path() -> Path:
    """Return an isolated memory file for the current Streamlit session."""
    session_id = st.session_state.get("memory_session_id")
    if not session_id:
        session_id = uuid4().hex
        st.session_state["memory_session_id"] = session_id

    session_dir = Path(tempfile.gettempdir()) / "study_agent_sessions"
    session_dir.mkdir(parents=True, exist_ok=True)
    memory_path = session_dir / f"{session_id}.json"
    seed_path = PROJECT_ROOT / "data" / "memory.example.json"
    if not memory_path.exists() and seed_path.exists():
        shutil.copyfile(seed_path, memory_path)
    return memory_path


def load_agents() -> dict[str, Any]:
    from study_agent.agents.planner import LearningPlanAgent
    from study_agent.agents.summary_agent import LearningSummaryAgent
    from study_agent.agents.today_action import TodayActionAgent
    from study_agent.memory.storage import JsonMemoryStore
    from study_agent.scheduler.proactive_scheduler import ProactiveScheduler
    from study_agent.textbook.textbook_agent import TextbookAgent

    memory = JsonMemoryStore(session_memory_path())
    return {
        "memory": memory,
        "planner": LearningPlanAgent(memory=memory),
        "summary_agent": LearningSummaryAgent(memory=memory),
        "today_action_agent": TodayActionAgent(memory=memory),
        "scheduler": ProactiveScheduler(memory=memory),
        "textbook_agent": TextbookAgent(memory=memory),
    }


def render_style() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: light;
            --font-sans: Inter, "SF Pro Display", "SF Pro Text", -apple-system, BlinkMacSystemFont,
                "Segoe UI", "PingFang SC", "Microsoft YaHei", "Noto Sans SC",
                "Helvetica Neue", Arial, sans-serif;
            --bg-page: #f8fafc;
            --bg-card: #ffffff;
            --text-strong: #111827;
            --text-main: #1f2937;
            --text-body: #374151;
            --text-muted: #6b7280;
            --border-soft: #edf0f3;
            --border-form: #e5e7eb;
        }
        html,
        body,
        .stApp {
            background: var(--bg-page) !important;
            color: var(--text-main) !important;
            font-family: var(--font-sans) !important;
            font-size: 15px;
            line-height: 1.7;
        }
        #MainMenu,
        footer {
            display: none !important;
            visibility: hidden !important;
            pointer-events: none !important;
        }
        header {
            background: transparent !important;
        }
        div[data-testid="collapsedControl"] {
            visibility: visible !important;
            pointer-events: auto !important;
        }
        .stMarkdown,
        .stMarkdown p,
        .stMarkdown li,
        .stCaptionContainer,
        .stTextInput,
        .stTextArea,
        .stNumberInput,
        .stSelectbox,
        .stMultiSelect,
        .stRadio,
        .stCheckbox,
        .card {
            font-family: var(--font-sans) !important;
        }
        h1, h2, h3, h4, h5 {
            color: var(--text-strong) !important;
            font-family: var(--font-sans) !important;
            letter-spacing: -0.02em !important;
        }
        .block-container {
            max-width: 960px;
            padding-top: 4.5rem;
            padding-left: 2rem;
            padding-right: 2rem;
            padding-bottom: 4rem;
        }
        [data-testid="stSidebar"] {
            background: #fafafa !important;
            border-right: 1px solid #eef0f3;
            color: var(--text-main) !important;
        }
        section[data-testid="stSidebar"],
        section[data-testid="stSidebar"] .stMarkdown,
        section[data-testid="stSidebar"] .stRadio,
        section[data-testid="stSidebar"] .stButton {
            font-family: var(--font-sans) !important;
        }
        section[data-testid="stSidebar"] h3 {
            font-size: 15px !important;
            font-weight: 650 !important;
            color: var(--text-strong) !important;
            letter-spacing: -0.01em !important;
            margin-bottom: .6rem !important;
        }
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] div {
            color: var(--text-body);
        }
        section[data-testid="stSidebar"] [role="radiogroup"] {
            gap: .35rem;
        }
        section[data-testid="stSidebar"] [role="radio"] {
            border-radius: 10px;
            padding: .48rem .62rem;
            color: var(--text-body) !important;
            transition: background-color .15s ease, box-shadow .15s ease;
        }
        section[data-testid="stSidebar"] [role="radio"]:hover {
            background: #f1f5f9;
            box-shadow: 0 1px 2px rgba(15, 23, 42, .04);
        }
        section[data-testid="stSidebar"] [aria-checked="true"] {
            background: #eef2ff;
            color: var(--text-strong) !important;
            font-weight: 560;
        }
        div[data-testid="stSegmentedControl"] {
            margin-bottom: .35rem;
        }
        div[data-testid="stSegmentedControl"] button,
        button[data-testid="stBaseButton-segmented_control"] {
            background: #ffffff !important;
            border-color: #e5e7eb !important;
            color: #374151 !important;
            font-family: var(--font-sans) !important;
            font-size: 14px !important;
            font-weight: 500 !important;
            box-shadow: none !important;
        }
        div[data-testid="stSegmentedControl"] button:hover,
        button[data-testid="stBaseButton-segmented_control"]:hover {
            background: #f8fafc !important;
            color: #111827 !important;
        }
        div[data-testid="stSegmentedControl"] button[aria-pressed="true"],
        button[data-testid="stBaseButton-segmented_control"][kind="segmented_controlActive"] {
            background: #eef2ff !important;
            border-color: #c7d2fe !important;
            color: #111827 !important;
        }
        div[data-testid="stSegmentedControl"] button p,
        button[data-testid="stBaseButton-segmented_control"] p {
            color: inherit !important;
            font-size: inherit !important;
            font-weight: inherit !important;
            white-space: nowrap !important;
        }
        h1 {
            font-size: 2rem !important;
            line-height: 1.28 !important;
            font-weight: 700 !important;
            color: var(--text-strong) !important;
            margin-bottom: .35rem !important;
        }
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] p {
            color: var(--text-muted) !important;
            font-size: .95rem !important;
            line-height: 1.65 !important;
            font-weight: 400 !important;
        }
        .section-title {
            font-size: 1.2rem;
            line-height: 1.45;
            font-weight: 600;
            color: var(--text-strong);
            margin: 1.65rem 0 .8rem;
            letter-spacing: -0.01em;
        }
        .card {
            border: 1px solid var(--border-soft);
            border-radius: 16px;
            padding: 1.1rem 1.35rem;
            background: var(--bg-card);
            margin-bottom: 1rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, .03);
        }
        .plan-card { border-left: 3px solid #8b9bff; }
        .alert-card {
            border-left: 3px solid #d6b56d;
            background: #fffdfa;
        }
        .card-title {
            font-size: 1.02rem;
            line-height: 1.45;
            font-weight: 600;
            color: var(--text-strong);
            margin-bottom: .4rem;
            letter-spacing: -0.005em;
        }
        .memo-group-title {
            color: var(--text-strong);
            font-size: .98rem;
            font-weight: 650;
            line-height: 1.45;
            margin: .15rem 0 .2rem;
            padding-bottom: .55rem;
            border-bottom: 1px solid var(--border-soft);
        }
        .memo-brief-grid,
        .memo-history-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 1rem;
        }
        .memo-field {
            min-width: 0;
        }
        .memo-field-label {
            color: var(--text-muted) !important;
            font-size: .78rem;
            font-weight: 550;
            line-height: 1.45;
            margin-bottom: .28rem;
        }
        .memo-field-value {
            color: var(--text-main) !important;
            font-size: .91rem;
            font-weight: 500;
            line-height: 1.62;
            overflow-wrap: anywhere;
        }
        div[data-testid="stForm"] {
            background: #ffffff;
            border: 1px solid var(--border-soft);
            border-radius: 16px;
            padding: 1.25rem 1.4rem 1.35rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, .025);
        }
        div[data-testid="stForm"] [data-testid="stVerticalBlock"] {
            gap: .72rem;
        }
        div[data-testid="stFormSubmitButton"] {
            padding-top: .25rem;
        }
        div[data-testid="stFormSubmitButton"] > button {
            width: 100% !important;
            min-height: 42px !important;
            border-radius: 12px !important;
            border: 1px solid var(--border-form) !important;
            background: #f9fafb !important;
            color: #111827 !important;
            font-family: var(--font-sans) !important;
            font-size: .92rem !important;
            font-weight: 500 !important;
            line-height: 1.45 !important;
            box-shadow: none !important;
        }
        div[data-testid="stFormSubmitButton"] > button:hover {
            background: #f3f4f6 !important;
            border-color: #d1d5db !important;
            color: #111827 !important;
        }
        div[data-testid="stFormSubmitButton"] > button p,
        div[data-testid="stFormSubmitButton"] > button div[data-testid="stMarkdownContainer"] p {
            color: inherit !important;
            font-size: inherit !important;
            font-weight: inherit !important;
            line-height: inherit !important;
        }
div[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {
            background: #2563eb !important;
            border-color: #2563eb !important;
            color: #ffffff !important;
        }
div[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover {
            background: #1d4ed8 !important;
            border-color: #1d4ed8 !important;
            color: #ffffff !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #ffffff;
            border-color: var(--border-soft) !important;
            border-radius: 16px !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, .025);
            margin-bottom: .9rem;
        }
        div[data-testid="stExpander"] {
            border: 1px solid var(--border-soft) !important;
            border-radius: 12px !important;
            background: #fbfcfd !important;
            box-shadow: none !important;
        }
        div[data-testid="stExpander"] summary {
            color: var(--text-main) !important;
            font-size: .88rem !important;
            font-weight: 500 !important;
        }
        .muted {
            color: var(--text-body);
            margin: 0;
            line-height: 1.72;
            font-size: .94rem;
            font-weight: 400;
        }
        .meta-row {
            display: flex;
            gap: .5rem;
            flex-wrap: wrap;
            margin: .25rem 0 .75rem;
        }
        .tag {
            display: inline-block;
            border-radius: 999px;
            padding: .18rem .55rem;
            background: #f3f4f6;
            color: #4b5563 !important;
            font-size: .78rem;
            line-height: 1.45;
            font-weight: 500;
        }
        .time-tag { background: #eef2ff; color: #4f46e5 !important; }
        .risk-tag { background: #fff7ed; color: #9a5b12 !important; }
        .priority-high { background: #fef2f2; color: #b42318 !important; }
        .priority-medium { background: #fff7ed; color: #9a5b12 !important; }
        .priority-low { background: #ecfdf3; color: #067647 !important; }
        .kv {
            display: grid;
            grid-template-columns: 112px 1fr;
            gap: .5rem .85rem;
            margin: .65rem 0 .1rem;
        }
        .kv-label {
            color: var(--text-muted) !important;
            font-weight: 500;
            font-size: .84rem;
            line-height: 1.6;
        }
        .kv-value {
            color: var(--text-main) !important;
            font-weight: 500;
            font-size: .92rem;
            line-height: 1.65;
        }
        ul { margin: .45rem 0 0 1.1rem; padding: 0; }
        li {
            margin: .28rem 0;
            color: var(--text-body) !important;
            line-height: 1.68;
            font-size: .94rem;
            font-weight: 400;
        }
        [data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid var(--border-soft);
            border-radius: 14px;
            padding: .75rem .9rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, .025);
        }
        [data-testid="stMetricLabel"],
        [data-testid="stMetricLabel"] * {
            color: var(--text-muted) !important;
            font-size: .8rem !important;
            font-weight: 500 !important;
        }
        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * {
            color: var(--text-strong) !important;
            font-size: 1.05rem !important;
            font-weight: 650 !important;
        }
        .stButton > button {
            width: 100%;
            border-radius: 12px !important;
            border: 1px solid var(--border-form) !important;
            background: #f9fafb !important;
            color: var(--text-strong) !important;
            font-size: .92rem !important;
            font-weight: 500 !important;
            line-height: 1.45 !important;
            padding: .62rem .9rem !important;
            box-shadow: none;
            transition: background-color .15s ease, border-color .15s ease, transform .15s ease;
        }
        .stButton > button:hover {
            border-color: #d1d5db !important;
            background: #f3f4f6 !important;
            color: var(--text-strong) !important;
            transform: translateY(-1px);
        }
        .stButton > button[kind="primary"] {
            background: #2563eb !important;
            border-color: #2563eb !important;
            color: #ffffff !important;
        }
        .stButton > button[kind="primary"] * {
            color: #ffffff !important;
        }
        .stButton > button[kind="primary"]:hover {
            background: #1d4ed8 !important;
            border-color: #1d4ed8 !important;
            color: #ffffff !important;
        }
        .stSelectbox div[data-baseweb="select"] > div,
        .stMultiSelect div[data-baseweb="select"] > div {
            background-color: #ffffff !important;
            border-color: var(--border-form) !important;
            color: var(--text-strong) !important;
            border-radius: 12px !important;
            box-shadow: none !important;
        }
        .stSelectbox div[data-baseweb="select"] span,
        .stSelectbox div[data-baseweb="select"] p,
        .stMultiSelect div[data-baseweb="select"] span,
        .stMultiSelect div[data-baseweb="select"] p {
            color: var(--text-strong) !important;
        }
        .stSelectbox div[data-baseweb="select"] svg,
        .stMultiSelect div[data-baseweb="select"] svg {
            color: #6b7280 !important;
            fill: #6b7280 !important;
        }
        .stSelectbox div[data-baseweb="select"]:focus-within,
        .stMultiSelect div[data-baseweb="select"]:focus-within {
            border-color: #c7d2fe !important;
            box-shadow: 0 0 0 3px rgba(99, 102, 241, .10) !important;
        }
        div[data-baseweb="popover"],
        ul[role="listbox"] {
            background-color: #ffffff !important;
            color: var(--text-main) !important;
        }
        li[role="option"] {
            background-color: #ffffff !important;
            color: var(--text-main) !important;
        }
        li[role="option"]:hover,
        li[role="option"][aria-selected="true"] {
            background-color: #f1f5f9 !important;
            color: var(--text-strong) !important;
        }
        .stNumberInput button {
            background: #f9fafb !important;
            border-color: var(--border-form) !important;
            color: var(--text-strong) !important;
        }
        .stNumberInput button:hover {
            background: #f3f4f6 !important;
            color: var(--text-strong) !important;
        }
        .stNumberInput button svg {
            color: #4b5563 !important;
            fill: #4b5563 !important;
        }
        .stTextInput label,
        .stTextArea label,
        .stNumberInput label,
        .stDateInput label {
            color: var(--text-main) !important;
            font-size: .9rem !important;
            font-weight: 500 !important;
            line-height: 1.55 !important;
        }
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input,
        .stDateInput input,
        div[data-baseweb="input"],
        div[data-baseweb="textarea"] {
            background-color: #ffffff !important;
            color: var(--text-strong) !important;
            border-color: var(--border-form) !important;
            border-radius: 12px !important;
            font-family: var(--font-sans) !important;
            font-size: .92rem !important;
            box-shadow: none !important;
        }
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input,
        .stDateInput input {
            padding: .62rem .75rem !important;
            line-height: 1.55 !important;
            caret-color: var(--text-strong) !important;
        }
        .stTextInput input::placeholder,
        .stTextArea textarea::placeholder,
        .stNumberInput input::placeholder,
        .stDateInput input::placeholder {
            color: #9ca3af !important;
            opacity: 1 !important;
        }
        .stTextInput input:focus,
        .stTextArea textarea:focus,
        .stNumberInput input:focus,
        .stDateInput input:focus,
        div[data-baseweb="input"]:focus-within,
        div[data-baseweb="textarea"]:focus-within {
            border-color: #c7d2fe !important;
            box-shadow: 0 0 0 3px rgba(99, 102, 241, .10) !important;
            outline: none !important;
        }
        div[data-testid="stButton"] button {
            font-family: var(--font-sans) !important;
        }
        [data-testid="stAlert"] {
            background: #f8fafc !important;
            border: 1px solid var(--border-soft) !important;
            border-radius: 14px !important;
            color: var(--text-main) !important;
        }
        [data-testid="stAlert"] * {
            color: var(--text-main) !important;
        }
        hr {
            border-color: #edf0f3 !important;
            margin: 1.2rem 0 !important;
        }
        div[data-testid="stFileUploader"] {
            background: #f9fafb !important;
            border: 1px dashed #d1d5db !important;
            border-radius: 14px !important;
            padding: 14px 16px !important;
            margin-top: .35rem;
            margin-bottom: 1rem;
        }
        div[data-testid="stFileUploader"] section {
            background: transparent !important;
            border: none !important;
            padding: 0 !important;
            min-height: 64px !important;
        }
        div[data-testid="stFileUploader"] section > div {
            gap: .65rem !important;
            align-items: center !important;
        }
        div[data-testid="stFileUploader"] button {
            width: auto !important;
            min-width: 96px !important;
            height: 36px !important;
            min-height: 36px !important;
            padding: 0 14px !important;
            border-radius: 10px !important;
            background: #ffffff !important;
            border: 1px solid #d1d5db !important;
            color: #111827 !important;
            font-family: var(--font-sans) !important;
            font-size: 14px !important;
            font-weight: 500 !important;
            line-height: 1.2 !important;
            white-space: nowrap !important;
            box-shadow: none !important;
            transform: none !important;
        }
        div[data-testid="stFileUploader"] button:hover {
            background: #f3f4f6 !important;
            border-color: #cbd5e1 !important;
            color: #111827 !important;
            transform: none !important;
        }
        div[data-testid="stFileUploader"] button [data-testid="stIconMaterial"],
        div[data-testid="stFileUploader"] button div[data-testid="stMarkdownContainer"] {
            display: none !important;
        }
        div[data-testid="stFileUploader"] button span[data-has-shortcut="false"]::after {
            content: "选择文件";
            color: #111827 !important;
            font-size: 14px !important;
            font-weight: 500 !important;
            line-height: 1.2 !important;
            white-space: nowrap !important;
        }
        div[data-testid="stFileUploader"] small,
        div[data-testid="stFileUploader"] span,
        div[data-testid="stFileUploader"] p {
            color: #6b7280 !important;
            font-size: 13px !important;
            line-height: 1.5 !important;
            white-space: normal !important;
        }
        div[data-testid="stFileUploader"] svg {
            color: #9ca3af !important;
            flex-shrink: 0 !important;
        }
        span[class*="material-symbols"],
        span[class*="material-icons"],
        span[class*="Material"],
        span[data-testid*="stIcon"],
        span[aria-hidden="true"],
        button[kind="header"] span,
        button[data-testid="stSidebarCollapseButton"] span,
        button[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"],
        div[data-testid="stSidebarCollapseButton"] span,
        div[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"],
        button[data-testid="stExpandSidebarButton"] span,
        button[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"],
        section[data-testid="stSidebar"] button[kind="header"] span,
        div[data-testid="collapsedControl"] span,
        div[data-testid="collapsedControl"] button span {
            font-family: "Material Symbols Rounded", "Material Symbols Outlined", "Material Icons" !important;
            font-weight: normal !important;
            font-style: normal !important;
            font-size: 24px !important;
            line-height: 1 !important;
            letter-spacing: normal !important;
            text-transform: none !important;
            display: inline-block !important;
            white-space: nowrap !important;
            word-wrap: normal !important;
            direction: ltr !important;
            -webkit-font-feature-settings: "liga" !important;
            -webkit-font-smoothing: antialiased !important;
            font-feature-settings: "liga" !important;
        }
        div[data-testid="collapsedControl"] button,
        button[data-testid="stSidebarCollapseButton"],
        div[data-testid="stSidebarCollapseButton"] button,
        button[data-testid="stExpandSidebarButton"],
        section[data-testid="stSidebar"] button[kind="header"] {
            width: 42px !important;
            height: 42px !important;
            min-width: 42px !important;
            overflow: hidden !important;
            color: transparent !important;
            position: relative !important;
            pointer-events: auto !important;
        }
        div[data-testid="collapsedControl"] button::after,
        button[data-testid="stSidebarCollapseButton"]::after,
        div[data-testid="stSidebarCollapseButton"] button::after,
        button[data-testid="stExpandSidebarButton"]::after,
        section[data-testid="stSidebar"] button[kind="header"]::after {
            content: "☰";
            color: #111827;
            font-size: 20px;
            position: absolute;
            left: 12px;
            top: 8px;
            line-height: 1;
            font-family: Arial, sans-serif !important;
        }
        div[data-testid="collapsedControl"] button span,
        button[data-testid="stSidebarCollapseButton"] span,
        div[data-testid="stSidebarCollapseButton"] button span,
        button[data-testid="stExpandSidebarButton"] span,
        section[data-testid="stSidebar"] button[kind="header"] span {
            color: transparent !important;
            font-size: 0 !important;
        }
        @media (max-width: 760px) {
            .block-container {
                padding-top: 3.5rem;
                padding-left: 1rem;
                padding-right: 1rem;
            }
            .kv { grid-template-columns: 1fr; }
            h1 { font-size: 1.72rem !important; }
            .card { padding: 1rem; }
            .memo-brief-grid,
            .memo-history-grid { grid-template-columns: 1fr; gap: .75rem; }
            div[data-testid="stForm"] { padding: 1rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_note(message: str, alert: bool = False) -> None:
    class_name = "alert-card" if alert else ""
    st.markdown(
        f'<div class="card {class_name}"><p class="muted">{html.escape(message)}</p></div>',
        unsafe_allow_html=True,
    )


def render_reminder_card(card: dict[str, Any]) -> None:
    priority = str(card.get("priority", "medium")).lower()
    priority_label = {"high": "高优先级", "medium": "中优先级", "low": "低优先级"}.get(
        priority, "中优先级"
    )
    related = item_text(card.get("related_memory")) if card.get("related_memory") else "暂无关联记忆"
    trigger_source = {
        "time_context": "当前时间自动触发",
        "demo_timeline": "全天时间轴演示",
    }.get(str(card.get("triggered_by") or ""), "学习状态触发")
    action_status = {
        "pending": "待执行",
        "advanced": "已推进",
        "reduced": "已缩短",
        "needs_support": "基础补强中",
        "completed": "今日已完成",
    }.get(str(card.get("action_status") or "pending"), "待执行")
    st.markdown(
        f"""
        <div class="card alert-card">
            <div class="meta-row">
                <span class="tag time-tag">{esc(card.get("time_label") or display_time(card.get("created_at")))}</span>
                <span class="tag priority-{html.escape(priority)}">{html.escape(priority_label)}</span>
                <span class="tag">{html.escape(action_status)}</span>
            </div>
            <div class="card-title">{esc(card.get("title"))}</div>
            <p class="muted">{esc(card.get("message"))}</p>
            <div class="kv">
                <div class="kv-label">触发原因</div><div class="kv-value">{esc(card.get("trigger"))}</div>
                <div class="kv-label">建议动作</div><div class="kv-value">{esc(card.get("suggested_action"))}</div>
                <div class="kv-label">关联记忆</div><div class="kv-value">{html.escape(related)}</div>
                <div class="kv-label">触发方式</div><div class="kv-value">{html.escape(trigger_source)}</div>
                <div class="kv-label">计划时间</div><div class="kv-value">{esc(card.get("scheduled_for") or card.get("time_label"))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_textbook_summary(textbook: dict[str, Any] | None, compact: bool = False) -> None:
    if not textbook:
        render_note("当前还没有选择教材。系统会暂时使用本地默认教材目录生成计划。")
        return
    chapters = items(textbook.get("chapters"))[:8]
    reason = clean_textbook_reason(textbook.get("recommend_reason")) or "当前教材将作为学习计划和记忆画像的章节依据。"
    title = textbook.get("textbook_name") or textbook.get("title") or "未命名教材"
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="meta-row">
                <span class="tag">{esc(textbook.get("course"))}</span>
                <span class="tag">{html.escape(display_source(textbook.get("source_type") or textbook.get("source")))}</span>
            </div>
            <div class="card-title">{esc(title)}</div>
            <p class="muted">{esc(reason)}</p>
            <div class="kv">
                <div class="kv-label">来源</div><div class="kv-value">{esc(textbook.get("publisher_or_source") or textbook.get("source"))}</div>
                <div class="kv-label">适合人群</div><div class="kv-value">{esc(textbook.get("suitable_for"))}</div>
                <div class="kv-label">使用方式</div><div class="kv-value">{esc(textbook.get("suggested_usage") or "按章节生成计划，并结合学习备忘录调整优先级。")}</div>
            </div>
            {"" if compact else list_html(chapters)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_public_book(book: dict[str, Any]) -> None:
    subjects = "、".join(items(book.get("subject"))[:4]) or "暂无主题"
    languages = "、".join(items(book.get("language"))[:3]) or "未知语言"
    public_url = safe_text(book.get("public_url"), "https://openlibrary.org")
    st.markdown(
        f"""
        <div class="card">
            <div class="meta-row">
                <span class="tag">开放图书馆</span>
                <span class="tag">{esc(book.get("first_publish_year"))}</span>
                <span class="tag">{html.escape(languages)}</span>
            </div>
            <div class="card-title">{esc(book.get("title"))}</div>
            <div class="kv">
                <div class="kv-label">作者</div><div class="kv-value">{esc(book.get("author"))}</div>
                <div class="kv-label">主题</div><div class="kv-value">{html.escape(subjects)}</div>
                <div class="kv-label">公开链接</div><div class="kv-value"><a href="{html.escape(public_url)}" target="_blank">查看公开元数据</a></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def plan_duration_label(hours: float) -> str:
    minutes = max(int(round(float(hours) * 60)), 30)
    if minutes % 60 == 0:
        return f"{minutes // 60}小时"
    if minutes >= 60:
        return f"{minutes // 60}小时{minutes % 60}分钟"
    return f"{minutes}分钟"


def render_plan_day_editor(
    result: dict[str, Any],
    day: dict[str, Any],
    day_index: int,
    memory: Any,
) -> None:
    token = int(st.session_state.get("plan_edit_token", 0))
    with st.form(f"plan_day_editor_{day_index}_{token}"):
        st.markdown('<div class="memo-group-title">调整当天安排</div>', unsafe_allow_html=True)
        theme = st.text_input(
            "当天主题",
            value=safe_text(day.get("theme"), "当天学习主题"),
            key=f"plan_edit_theme_{day_index}_{token}",
        )
        tasks_text = st.text_area(
            "任务清单（每行一项）",
            value="\n".join(items(day.get("tasks"))),
            height=170,
            key=f"plan_edit_tasks_{day_index}_{token}",
        )
        duration_hours = st.number_input(
            "预计学习时长（小时）",
            min_value=0.5,
            max_value=10.0,
            value=float(day.get("duration_hours") or 1.0),
            step=0.5,
            format="%.1f",
            key=f"plan_edit_duration_{day_index}_{token}",
        )
        proactive_hint = st.text_area(
            "主动建议",
            value=safe_text(day.get("proactive_hint"), "完成后记录学习反馈"),
            height=90,
            key=f"plan_edit_hint_{day_index}_{token}",
        )
        checkpoint = st.text_area(
            "完成标准",
            value=safe_text(day.get("checkpoint"), "完成当天任务并记录结果"),
            height=90,
            key=f"plan_edit_checkpoint_{day_index}_{token}",
        )
        save_col, cancel_col = st.columns(2)
        saved = save_col.form_submit_button("保存修改", type="primary", use_container_width=True)
        cancelled = cancel_col.form_submit_button("取消", use_container_width=True)

    if cancelled:
        st.session_state.pop("plan_edit_index", None)
        safe_rerun()
    if not saved:
        return

    edited_tasks = [line.strip() for line in tasks_text.splitlines() if line.strip()]
    if not theme.strip() or not edited_tasks:
        st.warning("当天主题和任务清单不能为空，请至少保留一项具体任务。")
        return

    updated_plan = dict(result)
    updated_days = [dict(item) for item in result.get("daily_plan", [])]
    updated_day = dict(updated_days[day_index])
    updated_day.update(
        {
            "theme": theme.strip(),
            "tasks": edited_tasks,
            "duration_hours": float(duration_hours),
            "estimated_time": plan_duration_label(float(duration_hours)),
            "proactive_hint": proactive_hint.strip(),
            "checkpoint": checkpoint.strip(),
            "user_edited": True,
        }
    )
    for field in (
        "agent_adjusted_tasks",
        "agent_estimated_time",
        "agent_adjustment",
        "current_action",
        "action_status",
    ):
        updated_day.pop(field, None)
    updated_days[day_index] = updated_day
    updated_plan["daily_plan"] = updated_days
    updated_plan["user_edited"] = True
    st.session_state["plan_result"] = updated_plan
    try:
        persisted = memory.update_latest_plan(updated_plan)
    except Exception:
        persisted = False
    st.session_state["plan_edit_flash"] = (
        "当天计划已修改并同步到记忆中心。"
        if persisted
        else "当天计划已在当前页面更新，记忆同步暂时失败。"
    )
    st.session_state.pop("plan_edit_index", None)
    st.session_state["cards_version"] = ""
    safe_rerun()


def render_plan(result: dict[str, Any], memory: Any) -> None:
    flash = st.session_state.pop("plan_edit_flash", "")
    if flash:
        st.success(flash)
    st.markdown('<div class="section-title">学习计划总览</div>', unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    col1.metric("课程", safe_text(result.get("course")))
    col2.metric("考试日期", safe_text(result.get("exam_date")))
    col3.metric("计划天数", f"{len(result.get('daily_plan', []))} 天")

    if result.get("textbook_name"):
        st.markdown('<div class="section-title">教材依据</div>', unsafe_allow_html=True)
        render_note(
            f"本计划基于《{safe_text(result.get('textbook_name'))}》章节目录生成，并结合学习备忘录动态调整优先级。"
        )

    if result.get("plan_strategy"):
        render_note(safe_text(result.get("plan_strategy")))
    if result.get("adaptive_reason"):
        render_note(safe_text(result.get("adaptive_reason")))

    risks = items(result.get("risk_alerts"))
    if risks:
        st.markdown('<div class="section-title">风险提醒</div>', unsafe_allow_html=True)
        for risk in risks:
            render_note(risk, alert=True)

    phases = result.get("phases", [])
    if phases:
        st.markdown('<div class="section-title">分阶段复习策略</div>', unsafe_allow_html=True)
        phase_cols = st.columns(min(len(phases), 3))
        for index, phase in enumerate(phases):
            with phase_cols[index % len(phase_cols)]:
                st.markdown(
                    f"""
                    <div class="card">
                        <div class="card-title">{esc(phase.get("name"))}</div>
                        <div class="meta-row"><span class="tag">{esc(phase.get("range"))}</span></div>
                        <p class="muted">{esc(phase.get("strategy"))}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.markdown('<div class="section-title">每日学习卡片</div>', unsafe_allow_html=True)
    for day_index, day in enumerate(result.get("daily_plan", [])):
        display_tasks = items(day.get("agent_adjusted_tasks") or day.get("tasks"))
        display_duration = day.get("agent_estimated_time") or day.get("estimated_time") or f"{day.get('duration_hours')} 小时"
        action_status = {
            "advanced": "行动已推进",
            "reduced": "已缩短任务",
            "needs_support": "基础补强中",
            "completed": "今日已完成",
        }.get(str(day.get("action_status") or ""), "")
        meta = [
            display_time(day.get("date")),
            safe_text(day.get("stage")),
            f"距考试 {safe_text(day.get('days_to_exam'))} 天",
        ]
        if action_status:
            meta.append(action_status)
        with st.container(border=True):
            st.caption(" · ".join(meta))
            st.markdown(f"#### {markdown_text(day.get('theme'), '当天学习主题')}")
            st.markdown("**任务清单**")
            if display_tasks:
                for task in display_tasks:
                    st.markdown(f"- {markdown_text(task)}")
            else:
                st.caption("暂无任务")

            detail_col1, detail_col2 = st.columns(2)
            with detail_col1:
                st.markdown(f"**建议时长**  \n{markdown_text(display_duration)}")
                st.markdown(f"**教材章节**  \n{markdown_text(day.get('chapter'))}")
                st.markdown(f"**知识点**  \n{markdown_text(day.get('knowledge_point'))}")
            with detail_col2:
                st.markdown(
                    f"**安排依据**  \n{markdown_text(day.get('focus_reason') or '根据考试倒计时动态安排')}"
                )
                st.markdown(
                    f"**主动建议**  \n{markdown_text(day.get('proactive_hint') or '完成后记录学习反馈')}"
                )
                st.markdown(f"**完成标准**  \n{markdown_text(day.get('checkpoint'))}")
            if day.get("agent_adjustment"):
                st.info(f"学伴已调整：{safe_text(day.get('agent_adjustment'))}")
        edit_col, _ = st.columns([1, 5])
        if edit_col.button(
            "编辑",
            key=f"edit_plan_day_{day_index}_{safe_text(day.get('date'), str(day_index))}",
            use_container_width=True,
        ):
            st.session_state["plan_edit_index"] = day_index
            st.session_state["plan_edit_token"] = int(st.session_state.get("plan_edit_token", 0)) + 1
            safe_rerun()
        if st.session_state.get("plan_edit_index") == day_index:
            render_plan_day_editor(result, day, day_index, memory)

    reminders = result.get("proactive_reminders", [])
    if reminders:
        st.markdown('<div class="section-title">主动提醒建议</div>', unsafe_allow_html=True)
        for reminder in reminders:
            render_reminder_card(
                {
                    "created_at": reminder.get("time"),
                    "trigger": "计划提醒",
                    "title": reminder.get("title"),
                    "message": reminder.get("message"),
                    "suggested_action": "按提醒完成并记录学习反馈",
                }
            )


def render_today_action(action_agent: Any, memory: Any, profile: dict[str, Any]) -> None:
    flash = st.session_state.pop("today_action_flash", "")
    if flash:
        st.success(flash)

    try:
        decision = action_agent.decide(profile)
    except Exception:
        st.warning("今日行动暂时无法生成，请前往学习计划页面继续使用。")
        return

    days_left = decision.get("days_left")
    days_text = f"{days_left} 天" if isinstance(days_left, int) else "未设置"
    status_col1, status_col2, status_col3, status_col4 = st.columns(4)
    status_col1.metric("当前课程", safe_text(decision.get("course")))
    status_col2.metric("考试倒计时", days_text)
    status_col3.metric("复习风险", f"{safe_text(decision.get('risk_level'), '低')}风险")
    status_col4.metric("今日可用时间", f"{safe_text(decision.get('daily_hours'))} 小时")

    st.markdown('<div class="section-title">今天先做这一件事</div>', unsafe_allow_html=True)
    priority = safe_text(decision.get("priority"), "medium")
    priority_label = {"high": "高优先级", "medium": "中优先级", "low": "低优先级"}.get(priority, "中优先级")
    action_status = {
        "pending": "待执行",
        "advanced": "已推进",
        "reduced": "已缩短",
        "needs_support": "基础补强中",
        "completed": "今日已完成",
    }.get(safe_text(decision.get("action_status"), "pending"), "待执行")
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="meta-row">
                <span class="tag priority-{html.escape(priority)}">{html.escape(priority_label)}</span>
                <span class="tag">预计 {esc(decision.get("expected_minutes"))} 分钟</span>
                <span class="tag">{esc(decision.get("chapter"))}</span>
                <span class="tag">{html.escape(action_status)}</span>
            </div>
            <div class="card-title">{esc(decision.get("title"))}</div>
            <div class="kv">
                <div class="kv-label">教材依据</div><div class="kv-value">{esc(decision.get("textbook_name"))}</div>
                <div class="kv-label">完成标准</div><div class="kv-value">{esc(decision.get("checkpoint"))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if decision.get("adjustment_notice"):
        st.success(safe_text(decision.get("adjustment_notice")))

    render_agent_execution_status(decision, memory)

    if not decision.get("has_plan"):
        render_note("当前没有有效学习计划。先生成计划后，Agent 才能根据教材、倒计时和记忆选择具体行动。", alert=True)
        if st.button("前往生成学习计划", type="primary", key="today_go_plan"):
            st.session_state["current_page"] = "学习计划"
            safe_rerun()
        return

    st.markdown('<div class="section-title">执行步骤</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="card">{list_html(items(decision.get("steps")))}</div>', unsafe_allow_html=True)

    if decision.get("day_completed"):
        st.success("今天的核心行动已经完成。Agent 已停止追加高强度任务，后续提醒会自动切换为轻量复盘。")
        if st.button("去完善今日学习备忘录", key="today_go_memo"):
            st.session_state["current_page"] = "学习备忘录"
            safe_rerun()
        return

    st.markdown('<div class="section-title">完成后告诉 Agent</div>', unsafe_allow_html=True)
    done_col, short_col, difficult_col = st.columns(3)
    feedback: str | None = None
    feedback_minutes: int | None = None
    if done_col.button("已完成", type="primary", key="today_action_done"):
        feedback = "completed"
    if short_col.button("时间不够", key="today_action_short"):
        feedback = "time_short"
    if difficult_col.button("仍有困难", key="today_action_difficult"):
        feedback = "difficult"

    natural_col, send_col = st.columns([5, 1])
    natural_feedback = natural_col.text_input(
        "一句话反馈",
        placeholder="例如：只有 20 分钟、还是看不懂、已经完成",
        key="today_action_natural_feedback",
        label_visibility="collapsed",
    )
    if send_col.button("发送反馈", key="today_action_send_feedback", use_container_width=True):
        interpreted = action_agent.interpret_feedback(natural_feedback)
        if interpreted.get("recognized"):
            feedback = safe_text(interpreted.get("feedback"), "")
            feedback_minutes = interpreted.get("available_minutes")
        else:
            st.info("我暂时没理解这句话。可以说“只有 20 分钟”“还是看不懂”或“已经完成”。")
    if feedback:
        try:
            result = action_agent.record_feedback(decision, feedback, available_minutes=feedback_minutes)
            st.session_state["today_action_flash"] = safe_text(result.get("message"), "学习反馈已记录。")
            latest_plan = memory.latest_active_plan()
            if isinstance(latest_plan, dict) and isinstance(latest_plan.get("plan"), dict):
                st.session_state["plan_result"] = latest_plan["plan"]
            st.session_state["cards_version"] = ""
            safe_rerun()
        except Exception:
            st.warning("学习反馈暂时未能保存，请前往学习备忘录手动记录。")


def render_agent_execution_status(decision: dict[str, Any], memory: Any) -> None:
    """Show a compact, user-facing trace without exposing internal payloads."""
    reasons = [reason for reason in items(decision.get("reasons")) if reason != "暂无"]
    memory_reason = next(
        (
            reason
            for reason in reasons
            if any(marker in reason for marker in ("昨天", "记忆中心", "连续", "计划"))
        ),
        "已读取当前课程、考试倒计时和今日计划。",
    )
    source_label = {
        "memo_priority": "优先处理昨日设定的首要任务",
        "memo_unfinished": "优先续做昨日未完成任务",
        "memo_blocker": "先解除昨日记录的具体卡点",
        "repeated_unfinished": "优先处理连续积压任务",
        "weak_point": "优先补强高频薄弱点",
        "feedback_difficult": "根据困难反馈切换为基础补强",
        "feedback_time_short": "根据时间反馈保留轻量版本",
        "today_plan": "执行今日计划中的首个核心主题",
        "plan_progress": "上一项已完成，推进到下一项",
        "day_completed": "今日核心任务已完成，转为轻量复盘",
        "missing_plan": "先建立一份有效学习计划",
    }.get(safe_text(decision.get("source"), ""), "生成当前最优先行动")

    execution_loop = decision.get("execution_loop", {})
    if not isinstance(execution_loop, dict):
        execution_loop = {}
    signals = [safe_text(item, "") for item in items(execution_loop.get("signals"))]
    sensed = "；".join(item for item in signals[:2] if item) or memory_reason
    candidate_count = int(execution_loop.get("candidate_count", 0) or 0)
    evidence: list[tuple[str, str]] = [
        ("感知状态", sensed),
        ("比较候选", f"已比较 {candidate_count} 个可执行重点" if candidate_count else "使用当前有效计划"),
        ("执行行动", source_label),
    ]
    try:
        state = memory.today_action_state(
            course=safe_text(decision.get("course"), ""),
            plan_id=safe_text(decision.get("plan_id"), ""),
        ) or {}
    except Exception:
        state = {}

    feedback = {
        "completed": "已完成",
        "time_short": "时间不够",
        "difficult": "仍有困难",
    }.get(safe_text(state.get("last_feedback"), ""))
    adjustment = {
        "advanced": "已推进到今天的下一项任务",
        "reduced": f"已把任务压缩至 {safe_text(decision.get('expected_minutes'), '20')} 分钟",
        "needs_support": "已暂停原任务并切换为基础补强",
        "completed": "已停止追加高强度任务",
    }.get(safe_text(decision.get("action_status"), ""))
    if feedback:
        evidence.append(("反馈调整", feedback))
    if adjustment:
        evidence[-1] = ("反馈调整", f"{feedback or '已接收'}，{adjustment}")
    elif not feedback:
        evidence.append(("反馈调整", "等待完成、时间不足或仍有困难的反馈"))

    with st.container(border=True):
        st.caption("Agent 执行闭环")
        columns = st.columns(len(evidence))
        for column, (label, text) in zip(columns, evidence):
            with column:
                st.markdown(f"**{label}**")
                st.caption(text)
        sync_text = "反馈后将同步学习计划、记忆中心和下一条主动提醒。"
        if feedback:
            sync_text = "已同步：学习计划、记忆中心和下一条主动提醒。"
        st.caption(sync_text)


def _memo_form_defaults(profile: dict[str, Any]) -> dict[str, Any]:
    courses = [course for course in items(profile.get("main_courses")) if course in PROFILE_COURSE_OPTIONS]
    return {
        "date": date.today(),
        "courses": courses or [primary_course(profile)],
        "learned_content": "",
        "completed_tasks": "",
        "unfinished_tasks": "",
        "strong_points": "",
        "weak_points": "",
        "blockers": "",
        "tomorrow_focus": "",
        "tomorrow_priority": "",
        "study_hours": float(profile.get("daily_hours", 2.0) or 2.0),
        "study_status": "一般",
    }


def _queue_memo_form(record: dict[str, Any] | None, profile: dict[str, Any]) -> None:
    st.session_state["memo_form_pending"] = dict(record) if record else _memo_form_defaults(profile)


def _apply_pending_memo_form(profile: dict[str, Any]) -> None:
    if "memo_form_pending" not in st.session_state:
        return
    pending = st.session_state.pop("memo_form_pending")
    defaults = _memo_form_defaults(profile)
    if isinstance(pending, dict):
        defaults.update(pending)
    try:
        memo_date = date.fromisoformat(str(defaults.get("date"))[:10])
    except ValueError:
        memo_date = date.today()
    st.session_state["memo_date"] = memo_date
    for field in ("courses", "completed_tasks", "unfinished_tasks", "weak_points"):
        st.session_state[f"memo_{field}"] = defaults.get(field)


def render_memo_brief(brief: dict[str, Any]) -> None:
    st.markdown('<div class="section-title">今日备忘</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="memo-brief-grid">
                <div class="memo-field"><div class="memo-field-label">今日完成</div><div class="memo-field-value">{esc(brief.get("today_completed"))}</div></div>
                <div class="memo-field"><div class="memo-field-label">今日未完成</div><div class="memo-field-value">{esc(brief.get("today_unfinished"))}</div></div>
                <div class="memo-field"><div class="memo-field-label">今日薄弱项</div><div class="memo-field-value">{esc(brief.get("today_weak_point"))}</div></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_memo_history(summary_agent: Any, memory: Any, profile: dict[str, Any]) -> None:
    st.markdown('<div class="section-title">最近学习备忘录</div>', unsafe_allow_html=True)
    records = memory.recent_learning_memos(7)
    if not records:
        render_note("最近 7 天还没有学习备忘录。")
        return
    for record in records:
        record_id = safe_text(record.get("id"), "memo")
        brief = summary_agent.build_brief(record)
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="meta-row">
                    <span class="tag time-tag">{esc(record.get("date"))}</span>
                </div>
                <div class="card-title">{html.escape('、'.join(items(record.get("courses"))) or '学习记录')}</div>
                <div class="memo-history-grid">
                    <div class="memo-field"><div class="memo-field-label">今日完成</div><div class="memo-field-value">{esc(brief.get("today_completed"))}</div></div>
                    <div class="memo-field"><div class="memo-field-label">今日未完成</div><div class="memo-field-value">{esc(record.get("unfinished_tasks"))}</div></div>
                    <div class="memo-field"><div class="memo-field-label">今日薄弱项</div><div class="memo-field-value">{esc(record.get("weak_points") or record.get("blockers"))}</div></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            spacer_col, edit_col, delete_col = st.columns([3, 1, 1])
            if edit_col.button("编辑", key=f"edit_memo_{record_id}"):
                st.session_state["editing_memo_id"] = record_id
                _queue_memo_form(record, profile)
                safe_rerun()
            if delete_col.button("删除", key=f"delete_memo_{record_id}"):
                try:
                    if summary_agent.delete_memo(record_id):
                        st.session_state["memo_flash"] = "学习备忘录已删除。"
                        if st.session_state.get("editing_memo_id") == record_id:
                            st.session_state.pop("editing_memo_id", None)
                            _queue_memo_form(None, profile)
                        safe_rerun()
                except Exception:
                    st.warning("这条备忘录暂时无法删除，请稍后重试。")


def render_study_memo_page(summary_agent: Any, memory: Any, profile: dict[str, Any]) -> None:
    _apply_pending_memo_form(profile)
    flash = st.session_state.pop("memo_flash", "")
    if flash:
        st.success(flash)
    editing_id = st.session_state.get("editing_memo_id")
    st.markdown('<div class="section-title">学习备忘录</div>', unsafe_allow_html=True)
    if editing_id:
        render_note("正在编辑一条历史备忘录，保存后会覆盖原记录。")

    default_values = _memo_form_defaults(profile)
    with st.form("study_memo_form"):
        st.markdown('<div class="memo-group-title">今日学习记录</div>', unsafe_allow_html=True)
        completed_tasks = st.text_area(
            "今日完成任务",
            height=120,
            placeholder="每行一项，例如：完成阅读理解练习 2 篇",
            key="memo_completed_tasks",
        )
        unfinished_tasks = st.text_area(
            "今日未完成任务",
            height=120,
            placeholder="没有可留空；有的话请写清具体任务",
            key="memo_unfinished_tasks",
        )
        weak_points = st.text_area(
            "今日薄弱项",
            height=120,
            placeholder="例如：定语从句关系词选择、阅读推断题",
            key="memo_weak_points",
        )
        saved = st.form_submit_button("保存今日记录", type="primary")

    if saved:
        memo_date = st.session_state.get("memo_date", default_values["date"])
        courses = items(st.session_state.get("memo_courses")) or default_values["courses"]
        payload = {
            "date": memo_date.isoformat(), "courses": courses,
            "learned_content": "", "completed_tasks": completed_tasks,
            "unfinished_tasks": unfinished_tasks, "strong_points": "",
            "weak_points": weak_points, "blockers": "",
            "tomorrow_focus": "", "tomorrow_priority": "",
            "study_hours": 0.0, "study_status": "一般",
        }
        if not any([completed_tasks.strip(), unfinished_tasks.strip(), weak_points.strip()]):
            st.warning("请至少填写今日完成任务、今日未完成任务或今日薄弱项中的一项。")
        else:
            try:
                result = summary_agent.save_memo(payload, record_id=editing_id)
                st.session_state["memo_last_brief"] = {
                    "today_completed": result["brief"].get("today_completed"),
                    "today_unfinished": result["record"].get("unfinished_tasks") or "今日没有记录未完成任务",
                    "today_weak_point": result["record"].get("weak_points") or "今日没有记录薄弱项",
                }
                st.session_state["memo_flash"] = "学习备忘录已保存，后续计划和提醒会读取这条记录。"
                st.session_state.pop("editing_memo_id", None)
                st.session_state["cards_version"] = ""
                _queue_memo_form(None, profile)
                safe_rerun()
            except Exception:
                st.warning("学习备忘录暂时无法保存，当前填写内容仍保留在页面中。")

    action_col1, action_col2, _ = st.columns([1, 1, 2])
    if action_col1.button("清空", key="clear_memo_form"):
        st.session_state.pop("editing_memo_id", None)
        _queue_memo_form(None, profile)
        safe_rerun()
    show_history = st.session_state.get("show_memo_history", True)
    if action_col2.button("收起历史记录" if show_history else "查看历史记录", key="toggle_memo_history"):
        st.session_state["show_memo_history"] = not show_history
        safe_rerun()

    if st.session_state.get("memo_last_brief"):
        render_memo_brief(st.session_state["memo_last_brief"])
    if st.session_state.get("show_memo_history", True):
        render_memo_history(summary_agent, memory, profile)


def render_profile_card(profile: dict[str, Any]) -> None:
    proactive_label = "开启" if profile.get("proactive_enabled", True) else "暂不开启"
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="card-title">学习画像</div>
            <div class="kv">
                <div class="kv-label">年级</div><div class="kv-value">{esc(profile.get("grade"))}</div>
                <div class="kv-label">学科方向</div><div class="kv-value">{esc(profile.get("major_direction"))}</div>
                <div class="kv-label">当前课程</div><div class="kv-value">{html.escape('、'.join(items(profile.get("main_courses"))) or '暂无')}</div>
                <div class="kv-label">学习目标</div><div class="kv-value">{esc(profile.get("learning_goal"))}</div>
                <div class="kv-label">基础水平</div><div class="kv-value">{esc(profile.get("level"))}</div>
                <div class="kv-label">每日学习时间</div><div class="kv-value">{esc(profile.get("daily_hours"))} 小时</div>
                <div class="kv-label">考试日期</div><div class="kv-value">{esc(profile.get("exam_date"))}</div>
                <div class="kv-label">自评薄弱点</div><div class="kv-value">{html.escape('、'.join(items(profile.get("weak_points"))) or '暂无')}</div>
                <div class="kv-label">学习偏好</div><div class="kv-value">{esc(profile.get("study_preference"))}</div>
                <div class="kv-label">主动提醒</div><div class="kv-value">{html.escape(proactive_label)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_onboarding(memory: Any) -> None:
    profile = get_user_profile(memory)
    st.markdown('<div class="section-title">初始化你的学习画像</div>', unsafe_allow_html=True)
    render_note("我会根据你的年级、课程、目标和薄弱点，为你生成更个性化的学习计划、教材推荐和主动提醒。")

    with st.form("onboarding_form"):
        st.markdown('<div class="section-title">基本信息</div>', unsafe_allow_html=True)
        col1, col2 = st.columns(2)
        grade = col1.selectbox("年级", GRADE_OPTIONS, index=GRADE_OPTIONS.index(profile.get("grade", "大二")) if profile.get("grade") in GRADE_OPTIONS else 1)
        major_direction = col2.selectbox(
            "学科方向",
            MAJOR_OPTIONS,
            index=MAJOR_OPTIONS.index(profile.get("major_direction", "数据科学 / 大数据")) if profile.get("major_direction") in MAJOR_OPTIONS else 1,
        )

        st.markdown('<div class="section-title">学习目标</div>', unsafe_allow_html=True)
        main_courses = st.multiselect(
            "当前主要课程",
            PROFILE_COURSE_OPTIONS,
            default=[course for course in profile.get("main_courses", ["高等数学"]) if course in PROFILE_COURSE_OPTIONS] or ["高等数学"],
        )
        col3, col4, col5 = st.columns(3)
        learning_goal = col3.selectbox(
            "当前学习目标",
            PROFILE_GOAL_OPTIONS,
            index=PROFILE_GOAL_OPTIONS.index(profile.get("learning_goal", "期末复习")) if profile.get("learning_goal") in PROFILE_GOAL_OPTIONS else 0,
        )
        level = col4.selectbox("基础水平", LEVEL_OPTIONS, index=LEVEL_OPTIONS.index(profile.get("level", "一般")) if profile.get("level") in LEVEL_OPTIONS else 1)
        daily_hours = col5.number_input("每日可学习时间", min_value=0.5, max_value=8.0, value=float(profile.get("daily_hours", 2.0)), step=0.5, format="%.1f")

        st.markdown('<div class="section-title">近期状态</div>', unsafe_allow_html=True)
        exam_date_value = st.date_input(
            "最近考试日期（可选）",
            value=optional_date(profile.get("exam_date")) or date.today() + timedelta(days=7),
            min_value=date.today(),
            format="YYYY-MM-DD",
            key="onboarding_exam_date",
        )
        weak_text = st.text_input("当前最薄弱的内容", value="、".join(items(profile.get("weak_points"))), placeholder="例如：极限计算、英语阅读、Python循环、矩阵运算")
        col8, col9 = st.columns(2)
        study_preference = col8.selectbox(
            "学习习惯",
            STUDY_PREFERENCE_OPTIONS,
            index=STUDY_PREFERENCE_OPTIONS.index(profile.get("study_preference", "时间不固定")) if profile.get("study_preference") in STUDY_PREFERENCE_OPTIONS else 3,
        )
        proactive_choice = col9.radio(
            "是否开启主动提醒",
            ["开启", "暂不开启"],
            index=0 if profile.get("proactive_enabled", True) else 1,
            horizontal=True,
        )

        submitted = st.form_submit_button("开始使用学伴", type="primary")

    if submitted:
        new_profile = {
            "grade": grade,
            "major_direction": major_direction,
            "main_courses": main_courses or ["高等数学"],
            "learning_goal": learning_goal,
            "level": level,
            "daily_hours": float(daily_hours),
            "exam_date": exam_date_value.isoformat() if exam_date_value else "",
            "weak_points": split_weak_points(weak_text),
            "study_preference": study_preference,
            "proactive_enabled": proactive_choice == "开启",
        }
        save_user_profile(new_profile, memory)
        st.success("学习画像已建立，学伴将根据你的情况进行个性化推荐。")
        st.rerun()


def render_vocabulary_memory(memory: Any) -> None:
    vocabulary_items = memory.vocabulary_items()
    due_words = memory.due_vocabulary()
    st.markdown('<div class="section-title">个人生词本</div>', unsafe_allow_html=True)
    summary_col1, summary_col2, summary_col3 = st.columns(3)
    summary_col1.metric("生词总数", f"{len(vocabulary_items)} 个")
    summary_col2.metric("今日待复习", f"{len(due_words)} 个")
    learning_count = sum(1 for item in vocabulary_items if item.get("status") != "mastered")
    summary_col3.metric("学习中", f"{learning_count} 个")
    if not vocabulary_items:
        render_note("还没有个人生词。在线查询成功后，点击“加入生词本”即可建立复习记录。")
        return

    for item in vocabulary_items[:12]:
        word = safe_text(item.get("word"), "word")
        due = any(safe_text(due_item.get("word"), "").lower() == word.lower() for due_item in due_words)
        review_tag = (
            '<span class="tag risk-tag">今日到期</span>'
            if due
            else '<span class="tag">按计划复习</span>'
        )
        st.markdown(
            f"""
            <div class="card">
                <div class="meta-row">
                    <span class="tag">掌握等级 {esc(item.get("mastery_level"))}/5</span>
                    <span class="tag">复习 {esc(item.get("review_count"))} 次</span>
                    {review_tag}
                </div>
                <div class="card-title">{html.escape(word)} <span class="muted">{html.escape(safe_text(item.get("phonetic"), ""))}</span></div>
                <p class="muted">{html.escape(safe_text(item.get("meaning_summary"), "在线英文定义"))}</p>
                <div class="kv">
                    <div class="kv-label">词性</div><div class="kv-value">{html.escape(safe_text(item.get("part_of_speech"), "未标注"))}</div>
                    <div class="kv-label">下次复习</div><div class="kv-value">{html.escape(display_time(item.get("next_review_at")))}</div>
                    <div class="kv-label">数据来源</div><div class="kv-value">{esc(item.get("source"))}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        action1, action2, action3, action4 = st.columns(4)
        if action1.button("还不熟", key=f"vocab_again_{word}"):
            memory.review_vocabulary(word, "还不熟")
            safe_rerun()
        if action2.button("今天复习过", key=f"vocab_reviewed_{word}"):
            memory.review_vocabulary(word, "有点印象")
            safe_rerun()
        if action3.button("已经掌握", key=f"vocab_mastered_{word}"):
            memory.review_vocabulary(word, "已掌握")
            safe_rerun()
        if action4.button("移出生词本", key=f"vocab_remove_{word}"):
            memory.remove_vocabulary(word)
            safe_rerun()


def render_memory_management(memory: Any) -> None:
    st.markdown('<div class="section-title">记忆管理</div>', unsafe_allow_html=True)
    render_note("可清空学习备忘录、计划、提醒记录、今日任务和生词本；学习画像与当前教材会保留。")
    if st.button("重置记忆中心", key="memory_reset_start"):
        st.session_state["memory_reset_confirm"] = True
    if st.session_state.get("memory_reset_confirm"):
        st.warning("此操作会永久删除当前学习历史，且无法撤销。")
        confirm_col, cancel_col = st.columns(2)
        if confirm_col.button("确认重置", type="primary", key="memory_reset_confirm_button"):
            memory.reset_learning_memory()
            clear_learning_memory_ui_state()
            st.session_state["memory_reset_confirm"] = False
            st.session_state["memory_reset_flash"] = "记忆中心已重置，学习画像和当前教材已保留。"
            safe_rerun()
        if cancel_col.button("取消", key="memory_reset_cancel"):
            st.session_state["memory_reset_confirm"] = False
            safe_rerun()


def render_memory_profile(memory: Any) -> None:
    user_profile = get_user_profile(memory)
    profile = memory.learning_profile()
    st.markdown('<div class="section-title">学习画像</div>', unsafe_allow_html=True)
    render_profile_card(user_profile)
    if st.button("修改学习画像", key="reset_profile_memory"):
        reset_user_profile()
    profile_col1, profile_col2, profile_col3 = st.columns(3)
    profile_col1.metric("当前主要课程", safe_text(profile.get("current_course")))
    profile_col2.metric("主要薄弱点", safe_text(profile.get("primary_weak_point")))
    profile_col3.metric("复习风险", f"{safe_text(profile.get('risk_level'))}风险")
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="kv">
                <div class="kv-label">最近状态</div><div class="kv-value">{esc(profile.get("recent_learning_status"))}</div>
                <div class="kv-label">高频薄弱点</div><div class="kv-value">{html.escape('、'.join(str(item.get('knowledge_point')) for item in profile.get('top_weak_points', [])) or '尚未识别')}</div>
                <div class="kv-label">Agent 判断</div><div class="kv-value">{esc(profile.get("agent_judgment"))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section-title">个性化建议</div>', unsafe_allow_html=True)
    for suggestion in profile_suggestions(user_profile) + memory.personalized_suggestions():
        render_note(suggestion)


def render_memory_weak_points(weak_points: list[dict[str, Any]]) -> None:
    st.markdown('<div class="section-title">高频薄弱点排行</div>', unsafe_allow_html=True)
    if not weak_points:
        render_note("暂未识别薄弱点。连续记录学习备忘录后，系统会自动生成知识点排行。")
        return
    for index, point in enumerate(weak_points, start=1):
        st.markdown(
            f"""
            <div class="card">
                <div class="meta-row">
                    <span class="tag">第 {index} 位</span>
                    <span class="tag">{esc(point.get("source"))}</span>
                    <span class="tag risk-tag">出现 {esc(point.get("count"))} 次</span>
                </div>
                <div class="card-title">{esc(point.get("knowledge_point"))}</div>
                <div class="kv">
                    <div class="kv-label">最近出现</div><div class="kv-value">{html.escape(display_time(point.get("latest_at")))}</div>
                    <div class="kv-label">建议处理</div><div class="kv-value">{esc(point.get("suggested_action"))}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_memory_trends(memory: Any) -> None:
    st.markdown('<div class="section-title">近 7 天学习趋势</div>', unsafe_allow_html=True)
    try:
        trend = memory.learning_trends(days=7)
    except Exception:
        st.info("学习趋势暂时无法读取，其他记忆功能仍可正常使用。")
        return

    has_evidence = bool(trend.get("record_count") or trend.get("tracked_actions"))
    completion = f"{int(trend.get('completion_rate', 0))}%" if has_evidence else "待积累"
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("核心行动完成率", completion)
    col2.metric("延期任务", f"{int(trend.get('deferred_tasks', 0))} 项")
    col3.metric("Agent 主动调整", f"{int(trend.get('agent_adjustments', 0))} 次")
    col4.metric("连续记录", f"{int(trend.get('record_streak', 0))} 天")

    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="card-title">薄弱点变化</div>
            <div class="kv">
                <div class="kv-label">当前高频项</div><div class="kv-value">{esc(trend.get('top_weak_point'))}</div>
                <div class="kv-label">近 7 天变化</div><div class="kv-value">{esc(trend.get('weak_point_trend'))}</div>
                <div class="kv-label">有效备忘录</div><div class="kv-value">{int(trend.get('record_count', 0))} 条</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not has_evidence:
        render_note("完成一次今日行动反馈或保存学习备忘录后，这里会开始形成真实趋势。")
    elif int(trend.get("agent_adjustments", 0)) > 0:
        render_note("这些调整来自你提交的“时间不够”或“仍有困难”反馈，不包含模拟数据。")


def render_memory_records(memory: Any, records: list[dict[str, Any]], legacy_records: list[Any]) -> None:
    st.markdown('<div class="section-title">最近学习记录</div>', unsafe_allow_html=True)
    if records:
        for record in memory.recent_learning_memos(7):
            st.markdown(
                f"""
                <div class="card">
                    <div class="meta-row"><span class="tag time-tag">{esc(record.get("date"))}</span></div>
                    <div class="card-title">{html.escape('、'.join(items(record.get("courses"))) or '学习记录')}</div>
                    <div class="kv">
                        <div class="kv-label">今日完成</div><div class="kv-value">{esc(record.get("completed_tasks") or record.get("learned_content"))}</div>
                        <div class="kv-label">今日未完成</div><div class="kv-value">{esc(record.get("unfinished_tasks"))}</div>
                        <div class="kv-label">今日薄弱项</div><div class="kv-value">{esc(record.get("weak_points") or record.get("blockers"))}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    elif legacy_records:
        render_note("当前只有旧版学习记录；新保存的内容会按精简备忘录格式展示。")
    else:
        render_note("暂无学习记录。")


def render_memory(memory: Any) -> None:
    flash = st.session_state.pop("memory_reset_flash", "")
    if flash:
        st.success(flash)

    data = memory.load()
    records = memory.learning_memos()
    legacy_records = data.get("study_records", [])
    plans = data.get("plans", [])
    events = data.get("scheduler_events", [])
    weak_points = memory.weak_points()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("薄弱点", f"{len(weak_points)} 个")
    col2.metric("学习记录", f"{len(records)} 条")
    col3.metric("学习计划", f"{len(plans)} 个")
    col4.metric("主动提醒", f"{len(events)} 次")

    nav_col, content_col = st.columns([1, 3.2], gap="large")
    with nav_col:
        with st.container(border=True):
            st.caption("记忆模块")
            section = st.session_state.get("memory_section", "学习画像")
            for option in ("学习画像", "学习趋势", "薄弱点", "学习记录", "个人生词本", "记忆管理"):
                label = f"● {option}" if section == option else option
                if st.button(label, key=f"memory_section_{option}", use_container_width=True):
                    st.session_state["memory_section"] = option
                    safe_rerun()
    with content_col:
        if section == "学习画像":
            render_memory_profile(memory)
        elif section == "学习趋势":
            render_memory_trends(memory)
        elif section == "薄弱点":
            render_memory_weak_points(weak_points)
        elif section == "学习记录":
            render_memory_records(memory, records, legacy_records)
        elif section == "个人生词本":
            render_vocabulary_memory(memory)
        else:
            render_memory_management(memory)


def render_textbook_center(textbook_agent: Any, memory: Any) -> None:
    user_profile = get_user_profile(memory)
    st.markdown('<div class="section-title">教材中心</div>', unsafe_allow_html=True)
    render_note("教材中心只使用公开图书元数据和本地章节目录，不下载教材正文，也不抓取受版权保护内容。")

    selected = memory.selected_textbook()
    if selected:
        st.markdown('<div class="section-title">当前教材</div>', unsafe_allow_html=True)
        render_textbook_summary(selected)

    col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
    default_course = primary_course(user_profile)
    course = col1.selectbox("课程", COURSE_OPTIONS, index=COURSE_OPTIONS.index(default_course) if default_course in COURSE_OPTIONS else 0)
    goal_default = user_profile.get("learning_goal", "期末复习")
    goal = col2.selectbox("学习目标", GOAL_OPTIONS, index=GOAL_OPTIONS.index(goal_default) if goal_default in GOAL_OPTIONS else 0)
    level_default = user_profile.get("level", "一般")
    level = col3.selectbox("基础水平", LEVEL_OPTIONS, index=LEVEL_OPTIONS.index(level_default) if level_default in LEVEL_OPTIONS else 1)
    exam_date = col4.date_input(
        "参考考试日期",
        value=optional_date(user_profile.get("exam_date")),
        format="YYYY-MM-DD",
    )

    st.markdown('<div class="section-title">本地推荐教材</div>', unsafe_allow_html=True)
    try:
        recommendations = textbook_agent.recommend_textbooks(
            course,
            goal,
            level,
            exam_date.isoformat() if exam_date else "",
            user_profile=user_profile,
        )
    except Exception:
        st.warning("本地教材推荐暂时不可用，请稍后再试。")
        recommendations = []

    if recommendations:
        for index, textbook in enumerate(recommendations):
            render_textbook_summary(textbook)
            if st.button(f"选择《{safe_text(textbook.get('textbook_name'))}》", key=f"select_local_{index}"):
                memory.save_selected_textbook(textbook)
                st.session_state["selected_textbook"] = textbook
                st.success("已选择教材。后续学习计划和记忆画像会优先参考该教材目录。")
                st.rerun()
    else:
        st.info("本地教材库暂未匹配到该课程，系统会使用默认复习目录。")

    st.markdown('<div class="section-title">开放图书馆搜索</div>', unsafe_allow_html=True)
    query_col, limit_col = st.columns([3, 1])
    query = query_col.text_input(
        "搜索公开图书元数据",
        value=course,
        placeholder="例如：高等数学、Python 程序设计、线性代数",
    )
    limit = limit_col.number_input("数量", min_value=1, max_value=8, value=5, step=1)
    if st.button("搜索开放图书馆"):
        try:
            st.session_state["open_library_books"] = textbook_agent.search_public_books(query, int(limit))
            if not st.session_state["open_library_books"]:
                st.info("开放图书馆暂无结果或网络不可用，可继续使用本地教材库。")
        except Exception:
            st.session_state["open_library_books"] = []
            st.warning("开放图书馆暂时无法访问，已切换为本地教材库兜底。")

    for index, book in enumerate(st.session_state.get("open_library_books", [])):
        render_public_book(book)
        if st.button(f"使用公开元数据：{safe_text(book.get('title'))}", key=f"select_open_{index}"):
            fallback = textbook_agent.default_textbook(course)
            selected_book = {
                "course": course,
                "textbook_name": book.get("title", "开放图书馆图书"),
                "publisher_or_source": "开放图书馆公开元数据",
                "chapters": fallback.get("chapters", []),
                "suitable_for": f"{course} 学习参考",
                "difficulty": "按课程目录",
                "tags": [course, "Open Library", "公开元数据"],
                "source_type": "open_library_metadata",
                "public_url": book.get("public_url", ""),
                "recommend_reason": "该条目来自开放图书馆公开元数据；章节安排使用本地课程目录作为合规兜底。",
                "suggested_usage": "用于确认教材/图书来源，同时学习计划仍围绕课程章节目录推进。",
                "priority": "medium",
                "matched_chapters": fallback.get("chapters", [])[:5],
            }
            memory.save_selected_textbook(selected_book)
            st.session_state["selected_textbook"] = selected_book
            st.success("已选择开放图书馆元数据，并使用本地章节目录作为计划依据。")
            st.rerun()

    st.markdown('<div class="section-title">上传教材目录</div>', unsafe_allow_html=True)
    outline_name = st.text_input("自定义教材名", value=f"{course} 自定义教材目录")
    uploaded = st.file_uploader("上传 .txt 目录文件", type=["txt"])
    if uploaded is not None:
        try:
            outline_text = uploaded.read().decode("utf-8")
        except UnicodeDecodeError:
            try:
                outline_text = uploaded.getvalue().decode("gb18030")
            except UnicodeDecodeError:
                outline_text = ""
        if not outline_text.strip():
            st.warning("目录文件读取失败，请上传 UTF-8 或常见中文编码的 txt 文件。")
        else:
            custom = textbook_agent.make_uploaded_outline(course, outline_name, outline_text)
            if custom.get("chapters"):
                render_textbook_summary(custom)
                if st.button("选择上传目录作为当前教材", type="primary"):
                    memory.save_selected_textbook(custom)
                    st.session_state["selected_textbook"] = custom
                    st.success("已选择上传目录。后续计划将围绕这些章节生成。")
                    st.rerun()
            else:
                st.warning("没有识别到有效章节。请确保 txt 中每一行是一条目录或章节。")


def main() -> None:
    render_style()
    st.title("学伴 Study Agent")
    st.caption("面向大学生的主动服务型学习 AI Agent 系统")

    try:
        modules = load_agents()
    except Exception as exc:
        st.write("系统已启动，但部分模块未加载。")
        st.exception(exc)
        return

    memory = modules["memory"]
    planner = modules["planner"]
    summary_agent = modules["summary_agent"]
    today_action_agent = modules["today_action_agent"]
    scheduler = modules["scheduler"]
    textbook_agent = modules["textbook_agent"]

    if "user_profile_initialized" not in st.session_state:
        saved_profile = memory.user_profile()
        if saved_profile:
            st.session_state["user_profile"] = saved_profile
            st.session_state["user_profile_initialized"] = True
        else:
            st.session_state["user_profile_initialized"] = False

    if not st.session_state.get("user_profile_initialized"):
        render_onboarding(memory)
        return

    user_profile = get_user_profile(memory)
    demo_flash = st.session_state.pop("competition_demo_flash", "")
    if demo_flash:
        st.success(demo_flash)
    pages = ["今日行动", "学习计划", "学习备忘录", "记忆中心", "教材中心"]
    if st.session_state.get("current_page") == "学习总结":
        st.session_state["current_page"] = "学习备忘录"
    if st.session_state.get("current_page") not in pages:
        st.session_state["current_page"] = "今日行动"
    st.session_state["top_nav_page"] = st.session_state["current_page"]
    st.session_state["sidebar_nav_page"] = st.session_state["current_page"]

    top_left, top_right = st.columns([3, 1])
    with top_left:
        if hasattr(st, "segmented_control"):
            st.segmented_control(
                "页面导航",
                pages,
                label_visibility="collapsed",
                key="top_nav_page",
                on_change=sync_current_page,
                args=("top_nav_page",),
            )
        else:
            st.radio(
                "页面导航",
                pages,
                horizontal=True,
                label_visibility="collapsed",
                key="top_nav_page",
                on_change=sync_current_page,
                args=("top_nav_page",),
            )
    with top_right:
        if st.button("重新设置学习画像", key="reset_profile_top"):
            reset_user_profile()
    page = st.session_state["current_page"]

    with st.sidebar:
        st.markdown("### 学伴导航")
        st.radio(
            "功能",
            pages,
            label_visibility="collapsed",
            key="sidebar_nav_page",
            on_change=sync_current_page,
            args=("sidebar_nav_page",),
        )
        page = st.session_state["current_page"]
        st.divider()
        st.markdown("### 主动提醒")
        if not user_profile.get("proactive_enabled", True):
            st.info("你暂未开启主动提醒，可在学习画像中开启。")
        else:
            if st.button("生成每日主动提醒"):
                try:
                    st.session_state["cards"] = scheduler.generate_cards(simulate=True)
                    st.session_state["cards_version"] = REMINDER_TIMELINE_VERSION
                except Exception:
                    st.warning("主动提醒暂时无法更新，其他学习功能仍可正常使用。")
                    st.session_state["cards"] = []
                    st.session_state["cards_version"] = REMINDER_TIMELINE_VERSION
            if (
                "cards" not in st.session_state
                or st.session_state.get("cards_version") != REMINDER_TIMELINE_VERSION
            ):
                try:
                    st.session_state["cards"] = scheduler.generate_cards()
                    st.session_state["cards_version"] = REMINDER_TIMELINE_VERSION
                except Exception:
                    st.session_state["cards"] = []
                    st.session_state["cards_version"] = REMINDER_TIMELINE_VERSION
            for card in st.session_state.get("cards", []):
                render_reminder_card(card)
            if not st.session_state.get("cards"):
                st.info("当前时段暂无紧急提醒。可生成每日主动提醒，查看 Agent 的一天安排。")
        st.divider()
        if st.button("重新设置学习画像", key="reset_profile_sidebar"):
            reset_user_profile()
        reset_col, _ = st.columns([1, 1.4])
        if reset_col.button("重置数据", key="reset_demo_data", use_container_width=True):
            try:
                reset_competition_demo(modules)
                safe_rerun()
            except Exception:
                st.warning("数据暂时无法重置，现有页面仍可继续使用。")
        st.caption("隐私说明：学习画像和学习记录仅保存在当前演示会话，不会与其他访问者共享。")

    if page == "今日行动":
        try:
            render_today_action(today_action_agent, memory, user_profile)
        except Exception:
            st.warning("今日行动暂时无法加载，其他学习功能仍可正常使用。")

    elif page == "学习计划":
        st.markdown('<div class="section-title">生成学习计划</div>', unsafe_allow_html=True)
        if not st.session_state.get("plan_result"):
            latest_plan = memory.latest_active_plan()
            if isinstance(latest_plan, dict) and isinstance(latest_plan.get("plan"), dict):
                repaired_plan = planner.repair_placeholder_topics(latest_plan["plan"])
                st.session_state["plan_result"] = repaired_plan
                if repaired_plan != latest_plan["plan"]:
                    memory.update_latest_plan(repaired_plan)
        current_textbook = memory.selected_textbook()
        if current_textbook:
            render_textbook_summary(current_textbook, compact=True)
        col1, col2, col3, col4 = st.columns([1.3, 1, 1, 1])
        default_course = safe_text(current_textbook.get("course") if current_textbook else primary_course(user_profile), "高等数学")
        default_index = COURSE_OPTIONS.index(default_course) if default_course in COURSE_OPTIONS else 0
        course = col1.selectbox("课程", COURSE_OPTIONS, index=default_index)
        exam_date = col2.date_input(
            "考试日期",
            value=optional_date(user_profile.get("exam_date")) or date.today(),
            format="YYYY-MM-DD",
        )
        daily_hours = col3.number_input(
            "每日学习时长",
            min_value=0.5,
            max_value=10.0,
            value=float(user_profile.get("daily_hours", 2.0)),
            step=0.5,
            format="%.1f",
        )
        level = col4.selectbox("基础水平", LEVEL_OPTIONS, index=LEVEL_OPTIONS.index(user_profile.get("level", "一般")) if user_profile.get("level") in LEVEL_OPTIONS else 1)
        if st.button("生成自适应学习计划", type="primary"):
            try:
                plan_profile = {**user_profile, "level": level, "daily_hours": float(daily_hours), "exam_date": exam_date.isoformat()}
                save_user_profile(plan_profile, memory)
                st.session_state.pop("plan_edit_index", None)
                st.session_state["plan_result"] = planner.generate(course, exam_date.isoformat(), float(daily_hours), user_profile=plan_profile)
            except Exception:
                st.warning("学习计划暂时无法生成，请检查输入后重试。")
        if st.session_state.get("plan_result"):
            repaired_plan = planner.repair_placeholder_topics(st.session_state["plan_result"])
            if repaired_plan != st.session_state["plan_result"]:
                st.session_state["plan_result"] = repaired_plan
                memory.update_latest_plan(repaired_plan)
            render_plan(st.session_state["plan_result"], memory)
        else:
            render_note("输入课程和考试日期后，生成一份会参考教材、学习画像和备忘录的学习计划。")

    elif page == "学习备忘录":
        try:
            render_study_memo_page(summary_agent, memory, user_profile)
        except Exception:
            st.warning("学习备忘录暂时无法加载，其他学习功能仍可正常使用。")

    elif page == "记忆中心":
        st.markdown('<div class="section-title">记忆中心</div>', unsafe_allow_html=True)
        try:
            render_memory(memory)
        except Exception:
            st.warning("记忆画像暂时无法生成，请稍后刷新；其他学习功能不受影响。")

    else:
        try:
            render_textbook_center(textbook_agent, memory)
        except Exception:
            st.warning("教材中心暂时无法加载，其他学习功能仍可正常使用。")


if __name__ == "__main__":
    main()

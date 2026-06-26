from __future__ import annotations

import html
import sys
from pathlib import Path
from typing import Any

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from study_agent.agents.mistake_analyzer import MistakeAnalysisAgent
from study_agent.agents.planner import LearningPlanAgent
from study_agent.agents.summary_agent import LearningSummaryAgent
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler


st.set_page_config(page_title="学伴 Study Agent", page_icon="Study", layout="wide")


def _text(value: Any, fallback: str = "暂无") -> str:
    if value is None:
        return fallback
    if isinstance(value, (list, dict)):
        return fallback
    text = str(value).strip()
    return text or fallback


def _items(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [_item_text(item) for item in value]
    if isinstance(value, dict):
        return [f"{key}：{_item_text(item)}" for key, item in value.items()]
    return [_text(value)]


def _item_text(value: Any) -> str:
    if isinstance(value, dict):
        parts = [f"{key}：{_item_text(item)}" for key, item in value.items()]
        return "；".join(parts)
    if isinstance(value, list):
        return "；".join(_item_text(item) for item in value)
    return _text(value)


def _safe(value: Any) -> str:
    return html.escape(_text(value))


def _display_time(value: Any, include_seconds: bool = False) -> str:
    text = _text(value).replace("T", " ")
    if not include_seconds and len(text) >= 16:
        return text[:16]
    if include_seconds and len(text) >= 19:
        return text[:19]
    return text


def _safe_time(value: Any, include_seconds: bool = False) -> str:
    return html.escape(_display_time(value, include_seconds=include_seconds))


def _list_html(items: list[str]) -> str:
    if not items:
        return '<p class="muted">暂无内容</p>'
    return "<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in items) + "</ul>"


def render_style() -> None:
    st.markdown(
        """
        <style>
        html, body, [class*="css"] {
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
            color: #333333;
        }
        .stApp {
            background: #fbfbfa;
        }
        .block-container {
            max-width: 960px;
            padding-top: 4.75rem;
            padding-left: 2rem;
            padding-right: 2rem;
            padding-bottom: 4rem;
        }
        [data-testid="stSidebar"] {
            background: #f7f7f5;
            border-right: 1px solid #ececea;
        }
        [data-testid="stSidebar"] .block-container {
            padding-top: 3rem;
            padding-left: 1.15rem;
            padding-right: 1.15rem;
        }
        .sidebar-brand {
            color: #262626;
            font-size: 1rem;
            font-weight: 660;
            margin: .15rem 0 .2rem;
        }
        .sidebar-subtitle {
            color: #7a7a7a;
            font-size: .82rem;
            line-height: 1.45;
            margin-bottom: 1.45rem;
        }
        .nav-group {
            color: #6f6f6f;
            font-size: .76rem;
            font-weight: 650;
            letter-spacing: 0;
            margin: 1rem 0 .45rem;
        }
        .nav-item-active {
            background: #ffffff;
            border: 1px solid #e6e6e3;
            border-radius: 8px;
            color: #2f343d;
            font-size: .92rem;
            font-weight: 580;
            padding: .55rem .68rem;
            margin: .3rem 0;
            box-shadow: 0 1px 2px rgba(15, 15, 15, .04);
        }
        .sidebar-section-gap {
            height: .7rem;
        }
        h1 {
            font-size: 1.75rem !important;
            line-height: 1.35 !important;
            font-weight: 680 !important;
            letter-spacing: 0 !important;
            color: #1f1f1f !important;
            margin-bottom: .35rem !important;
        }
        h2, h3 {
            letter-spacing: 0 !important;
            color: #222222 !important;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li {
            color: #444444;
            font-size: .94rem;
            line-height: 1.65;
        }
        div[data-testid="stCaptionContainer"] {
            color: #707070;
            font-size: .92rem;
            padding-bottom: 1.25rem;
        }
        div[data-testid="stTabs"] {
            display: none;
        }
        .section-title {
            font-size: 1.06rem;
            font-weight: 650;
            color: #303030;
            margin: 1.35rem 0 .7rem;
        }
        .card {
            border: 1px solid #ececea;
            border-radius: 8px;
            padding: 1rem 1.1rem;
            background: #ffffff;
            margin-bottom: .95rem;
            box-shadow: 0 1px 2px rgba(15, 15, 15, .025);
        }
        .plan-card {
            border-left: 3px solid #6b7cff;
        }
        .alert-card {
            border-left: 3px solid #d0a85c;
            background: #fffdf8;
        }
        .note-card {
            border-left: 3px solid #8d95a6;
            background: #ffffff;
        }
        .memory-card {
            background: #ffffff;
        }
        .card-title {
            font-size: .98rem;
            font-weight: 650;
            color: #222222;
            margin-bottom: .35rem;
        }
        .meta-row {
            display: flex;
            gap: .45rem;
            flex-wrap: wrap;
            margin: .25rem 0 .65rem;
        }
        .tag {
            display: inline-block;
            border-radius: 999px;
            padding: .16rem .5rem;
            background: #f1f3f8;
            color: #465166;
            font-size: .76rem;
            font-weight: 560;
        }
        .time-tag {
            background: #f0f0ee;
            color: #5f5f5f;
        }
        .risk-tag {
            background: #f8f1e4;
            color: #7c5d1f;
        }
        .muted {
            color: #5f6368;
            margin: 0;
        }
        .kv {
            display: grid;
            grid-template-columns: 112px 1fr;
            gap: .45rem .75rem;
            margin: .5rem 0;
        }
        .kv-label {
            color: #767676;
            font-weight: 560;
            font-size: .9rem;
        }
        .kv-value {
            color: #303030;
            font-weight: 560;
            font-size: .92rem;
        }
        ul {
            margin: .35rem 0 0 1.1rem;
            padding: 0;
        }
        li {
            margin: .2rem 0;
            color: #444444;
        }
        .stButton > button {
            width: 100%;
            border-radius: 8px;
            border: 1px solid #e1e3e6;
            background: #f3f4f6;
            color: #374151;
            font-weight: 540;
            padding: .55rem .85rem;
            transition: all .12s ease;
            box-shadow: none;
        }
        .stButton > button:hover {
            border-color: #d5d8dd;
            background: #eaecef;
            color: #252b35;
            box-shadow: 0 1px 2px rgba(15, 15, 15, .04);
        }
        .stButton > button:active,
        .stButton > button:focus {
            border-color: #cfd3d9;
            background: #e5e7eb;
            color: #252b35;
            box-shadow: none;
        }
        [data-testid="stSidebar"] .stButton > button {
            justify-content: flex-start;
            text-align: left;
            background: #f3f4f6;
            border-color: transparent;
            padding: .5rem .68rem;
            margin: .08rem 0;
            font-size: .92rem;
        }
        [data-testid="stSidebar"] .stButton > button:hover {
            background: #ffffff;
            border-color: #e6e6e3;
            box-shadow: 0 1px 2px rgba(15, 15, 15, .035);
        }
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input,
        [data-baseweb="input"] input {
            border-radius: 8px;
            border-color: #ddddda;
            background: #ffffff;
        }
        div[data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #ececea;
            border-radius: 8px;
            padding: .75rem .85rem;
        }
        div[data-testid="stMetricLabel"] p {
            color: #777777;
            font-size: .82rem;
        }
        div[data-testid="stMetricValue"] {
            color: #222222;
            font-size: 1.05rem;
        }
        div[data-testid="stAlert"] {
            border-radius: 8px;
            border: 1px solid #ececea;
            background: #ffffff;
            color: #444444;
        }
        @media (max-width: 760px) {
            .block-container {
                padding-top: 4.25rem;
                padding-left: 1rem;
                padding-right: 1rem;
            }
            .kv {
                grid-template-columns: 1fr;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_header() -> None:
    st.title("学伴 Study Agent")
    st.caption("面向大学生的主动服务型学习 AI Agent 系统")


def render_note(message: str, tone: str = "note") -> None:
    class_name = "alert-card" if tone == "alert" else "note-card"
    st.markdown(
        f"""
        <div class="card {class_name}">
            <p class="muted">{html.escape(message)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_nav_item(label: str, page_name: str, key: str) -> None:
    if st.session_state.get("page") == page_name:
        st.markdown(f'<div class="nav-item-active">{html.escape(label)}</div>', unsafe_allow_html=True)
        return
    if st.button(label, key=key):
        st.session_state["page"] = page_name
        st.rerun()


def render_reminder_card(card: dict[str, Any]) -> None:
    title = _safe(card.get("title"))
    message = _safe(card.get("message"))
    action = _safe(card.get("suggested_action"))
    created_at = _safe_time(card.get("created_at"))
    trigger = _safe(card.get("trigger"))
    st.markdown(
        f"""
        <div class="card alert-card">
            <div class="meta-row">
                <span class="tag time-tag">{created_at}</span>
                <span class="tag risk-tag">{trigger}</span>
            </div>
            <div class="card-title">{title}</div>
            <p class="muted">{message}</p>
            <div class="meta-row"><span class="tag">建议动作：{action}</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_plan(result: dict[str, Any]) -> None:
    st.markdown('<div class="section-title">学习计划总览</div>', unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    col1.metric("课程", _text(result.get("course")))
    col2.metric("考试日期", _text(result.get("exam_date")))
    col3.metric("计划天数", f"{len(result.get('daily_plan', []))} 天")

    adaptive_reason = result.get("adaptive_reason")
    if adaptive_reason:
        render_note(_text(adaptive_reason))

    risks = _items(result.get("risk_alerts"))
    if risks:
        st.markdown('<div class="section-title">风险提醒</div>', unsafe_allow_html=True)
        for risk in risks:
            render_note(risk, tone="alert")

    phases = result.get("phases", [])
    if phases:
        st.markdown('<div class="section-title">分阶段复习策略</div>', unsafe_allow_html=True)
        phase_cols = st.columns(min(len(phases), 3))
        for index, phase in enumerate(phases):
            with phase_cols[index % len(phase_cols)]:
                st.markdown(
                    f"""
                    <div class="card">
                        <div class="card-title">{_safe(phase.get("name"))}</div>
                        <div class="meta-row"><span class="tag">{_safe(phase.get("range"))}</span></div>
                        <p class="muted">{_safe(phase.get("strategy"))}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.markdown('<div class="section-title">每日学习卡片</div>', unsafe_allow_html=True)
    for day in result.get("daily_plan", []):
        tasks = _list_html(_items(day.get("tasks")))
        st.markdown(
            f"""
            <div class="card plan-card">
                <div class="meta-row">
                    <span class="tag time-tag">{_safe_time(day.get("date"))}</span>
                    <span class="tag">{_safe(day.get("stage"))}</span>
                    <span class="tag">距考试 {_safe(day.get("days_to_exam"))} 天</span>
                </div>
                <div class="card-title">{_safe(day.get("theme"))}</div>
                {tasks}
                <div class="kv">
                    <div class="kv-label">建议时长</div>
                    <div class="kv-value">{_safe(day.get("duration_hours"))} 小时</div>
                    <div class="kv-label">检查点</div>
                    <div class="kv-value">{_safe(day.get("checkpoint"))}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_mistake(result: dict[str, Any]) -> None:
    st.markdown('<div class="section-title">错题分析结果</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="card">
            <div class="kv">
                <div class="kv-label">课程</div>
                <div class="kv-value">{_safe(result.get("course"))}</div>
                <div class="kv-label">错误类型</div>
                <div class="kv-value">{_safe(result.get("error_type"))}</div>
                <div class="kv-label">知识点</div>
                <div class="kv-value">{_safe(result.get("knowledge_point"))}</div>
                <div class="kv-label">主要原因</div>
                <div class="kv-value">{_safe(result.get("cause"))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="section-title">改进建议</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="card plan-card">
            {_list_html(_items(result.get("review_advice")))}
        </div>
        """,
        unsafe_allow_html=True,
    )

    next_practice = result.get("next_practice")
    if next_practice:
        st.markdown('<div class="section-title">下次练习策略</div>', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div class="card">
                {_list_html(_items(next_practice))}
            </div>
            """,
            unsafe_allow_html=True,
        )

    proactive_alert = result.get("proactive_alert")
    if proactive_alert:
        render_note(_text(proactive_alert), tone="alert")


def render_summary(result: dict[str, Any]) -> None:
    st.markdown('<div class="section-title">今日学习总结</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="card plan-card">
            <div class="card-title">总结</div>
            <p class="muted">{_safe(result.get("summary"))}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns(2)
    with left:
        st.markdown('<div class="section-title">问题分析</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="card">{_list_html(_items(result.get("problem_analysis")))}</div>',
            unsafe_allow_html=True,
        )
    with right:
        st.markdown('<div class="section-title">明日建议</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="card">{_list_html(_items(result.get("tomorrow_suggestions")))}</div>',
            unsafe_allow_html=True,
        )

    if result.get("memory_update_hint"):
        render_note(_text(result.get("memory_update_hint")))
    if result.get("proactive_follow_up"):
        render_note(_text(result.get("proactive_follow_up")))


def render_memory_center() -> None:
    data = memory.load()
    mistakes = data.get("mistakes", [])
    records = data.get("study_records", [])
    plans = data.get("plans", [])
    events = data.get("scheduler_events", [])

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("错题记忆", f"{len(mistakes)} 条")
    col2.metric("学习总结", f"{len(records)} 条")
    col3.metric("学习计划", f"{len(plans)} 个")
    col4.metric("主动提醒", f"{len(events)} 次")

    st.markdown('<div class="section-title">薄弱点排行</div>', unsafe_allow_html=True)
    weak_points = memory.weak_points()
    if weak_points:
        for item in weak_points:
            st.markdown(
                f"""
                <div class="card memory-card">
                    <div class="meta-row">
                        <span class="tag">{_safe(item.get("knowledge_point"))}</span>
                        <span class="tag risk-tag">出现 {_safe(item.get("count"))} 次</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        render_note("暂未记录薄弱点。录入错题后，系统会自动生成知识点排行。")

    left, right = st.columns(2)
    with left:
        st.markdown('<div class="section-title">最近错题</div>', unsafe_allow_html=True)
        if mistakes:
            for mistake in reversed(mistakes[-5:]):
                st.markdown(
                    f"""
                    <div class="card">
                        <div class="card-title">{_safe(mistake.get("knowledge_point"))}</div>
                        <div class="meta-row">
                            <span class="tag">{_safe(mistake.get("course"))}</span>
                            <span class="tag risk-tag">{_safe(mistake.get("error_type"))}</span>
                        </div>
                        <p class="muted">{_safe(mistake.get("description"))}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            render_note("暂无错题记录。")
    with right:
        st.markdown('<div class="section-title">最近学习总结</div>', unsafe_allow_html=True)
        if records:
            for record in reversed(records[-5:]):
                st.markdown(
                    f"""
                    <div class="card">
                        <div class="meta-row"><span class="tag time-tag">{_safe_time(record.get("created_at"))}</span></div>
                        <p class="muted">{_safe(record.get("summary"))}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            render_note("暂无学习总结。")


render_style()

memory = JsonMemoryStore()
planner = LearningPlanAgent(memory=memory)
mistake_agent = MistakeAnalysisAgent(memory=memory)
summary_agent = LearningSummaryAgent(memory=memory)
scheduler = ProactiveScheduler(memory=memory)

render_header()

if "page" not in st.session_state:
    st.session_state["page"] = "学习计划"

with st.sidebar:
    st.markdown(
        """
        <div class="sidebar-brand">学伴导航</div>
        <div class="sidebar-subtitle">主动规划、记录和复盘你的学习节奏。</div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="nav-group">📘 学习模块</div>', unsafe_allow_html=True)
    render_nav_item("📅 学习计划", "学习计划", "nav_plan")
    render_nav_item("📝 错题分析", "错题分析", "nav_mistake")
    st.markdown('<div class="sidebar-section-gap"></div>', unsafe_allow_html=True)
    st.markdown('<div class="nav-group">🧠 认知模块</div>', unsafe_allow_html=True)
    render_nav_item("🧾 学习总结", "学习总结", "nav_summary")
    render_nav_item("🧠 记忆中心", "记忆中心", "nav_memory")
    st.divider()
    st.markdown('<div class="nav-group">主动提醒</div>', unsafe_allow_html=True)
    if st.button("模拟一天提醒", use_container_width=True):
        st.session_state["cards"] = scheduler.generate_cards(simulate=True)
    cards = st.session_state.get("cards", [])
    if cards:
        for card in cards:
            render_reminder_card(card)
    else:
        st.caption("点击按钮后，系统会模拟晨间、午间、晚间主动服务。")

page = st.session_state["page"]

if page == "学习计划":
    st.markdown('<div class="section-title">生成学习计划</div>', unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1.3, 1, 1])
    course = col1.text_input("课程", value="高等数学")
    exam_date = col2.date_input("考试日期")
    daily_hours = col3.number_input("每日学习时长", min_value=0.5, max_value=10.0, value=2.0, step=0.5)
    if st.button("生成自适应学习计划"):
        st.session_state["plan_result"] = planner.generate(
            course=course,
            exam_date=exam_date.isoformat(),
            daily_hours=float(daily_hours),
        )
    if st.session_state.get("plan_result"):
        render_plan(st.session_state["plan_result"])
    else:
        render_note("输入课程和考试日期后，生成一份会参考错题记忆的学习计划。")

elif page == "错题分析":
    st.markdown('<div class="section-title">分析错题</div>', unsafe_allow_html=True)
    mistake_course = st.text_input("错题课程", value="高等数学")
    description = st.text_area("错题描述", height=140, placeholder="例如：极限题中等价无穷小条件判断错误...")
    if st.button("分析并写入错题记忆"):
        st.session_state["mistake_result"] = mistake_agent.analyze(description=description, course=mistake_course)
    if st.session_state.get("mistake_result"):
        render_mistake(st.session_state["mistake_result"])
    else:
        render_note("录入错题后，系统会识别错误类型、知识点，并给出后续练习策略。")

elif page == "学习总结":
    st.markdown('<div class="section-title">生成学习总结</div>', unsafe_allow_html=True)
    content = st.text_area("今日学习内容", height=140, placeholder="例如：复习了导数定义，完成 20 道练习...")
    if st.button("生成今日总结"):
        st.session_state["summary_result"] = summary_agent.summarize(content)
    if st.session_state.get("summary_result"):
        render_summary(st.session_state["summary_result"])
    else:
        render_note("记录今日学习内容后，系统会生成总结、问题分析和明日建议。")

elif page == "记忆中心":
    st.markdown('<div class="section-title">记忆中心</div>', unsafe_allow_html=True)
    render_memory_center()

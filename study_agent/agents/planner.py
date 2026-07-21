from __future__ import annotations

from datetime import timedelta
from math import ceil
from typing import Any

from study_agent.agents.base import BaseAgent
from study_agent.agents.priority_engine import LearningPriorityEngine
from study_agent.memory.models import PlanRecord
from study_agent.prompts.templates import BASE_SYSTEM_PROMPT, PLAN_PROMPT, render
from study_agent.textbook.textbook_agent import TextbookAgent
from study_agent.utils.time_tools import days_until, parse_date, today


COURSE_TOPICS: dict[str, list[str]] = {
    "高等数学": [
        "函数、极限与连续",
        "等价无穷小与极限变形",
        "导数定义与微分",
        "中值定理与导数应用",
        "不定积分方法",
        "定积分及其应用",
        "多元函数偏导数",
        "重积分与积分区域",
        "无穷级数判敛",
        "常微分方程",
    ],
    "线性代数": [
        "行列式计算",
        "矩阵运算与逆矩阵",
        "矩阵秩与初等变换",
        "线性方程组",
        "向量组线性相关性",
        "特征值与特征向量",
        "相似矩阵与对角化",
        "二次型",
    ],
    "大学英语": [
        "核心词汇与熟词生义",
        "长难句结构拆解",
        "阅读主旨与定位",
        "阅读推断题",
        "段落信息匹配",
        "翻译句型",
        "写作论证结构",
        "听力关键词与同义替换",
    ],
    "数据结构": [
        "时间与空间复杂度",
        "线性表",
        "栈、队列与递归",
        "树与二叉树遍历",
        "图的遍历与最短路径",
        "查找与散列表",
        "排序算法比较",
    ],
}

GENERIC_TOPICS = [
    "课程知识框架与核心概念",
    "第一重点章节的定义与条件",
    "第二重点章节的典型方法",
    "高频题型的识别线索",
    "跨章节综合应用",
    "易混概念与边界条件",
    "计算或论证规范",
    "历年题高频考点",
]

STAGE_ANGLES: dict[str, list[str]] = {
    "基础巩固": ["概念辨析", "公式条件", "例题拆解", "基础迁移", "章节串联"],
    "专题突破": ["题型识别", "方法对比", "薄弱点修复", "综合变式", "错因归纳"],
    "冲刺复盘": ["限时训练", "整卷复盘", "失分控制", "查漏补缺", "答题节奏"],
    "轻量复盘": ["考前清单"],
}

ENGLISH_STAGE_ANGLES: dict[str, list[str]] = {
    "基础巩固": ["语境理解", "结构辨析", "精读输入", "听辨训练", "表达输出"],
    "专题突破": ["限时应用", "证据定位", "错误辨析", "同义改写", "综合输出"],
    "冲刺复盘": ["题型实战", "失分复盘", "速度训练", "表达校正", "高频回顾"],
    "轻量复盘": ["考前轻复习"],
}

PROGRAMMING_STAGE_ANGLES: dict[str, list[str]] = {
    "基础巩固": ["概念验证", "代码跟踪", "最小实现", "边界测试", "知识串联"],
    "专题突破": ["独立实现", "调试定位", "复杂度比较", "变式练习", "代码复盘"],
    "冲刺复盘": ["限时编程", "错例修复", "接口回顾", "综合实现", "失分控制"],
    "轻量复盘": ["考前轻复习"],
}


class LearningPlanAgent(BaseAgent):
    def generate(
        self,
        course: str,
        exam_date: str,
        daily_hours: float = 2.0,
        user_profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        exam_day = parse_date(exam_date)
        remaining_days = max(days_until(exam_day), 1)
        daily_hours = min(max(float(daily_hours), 0.5), 10.0)
        context = self.memory.recent_context()
        if user_profile:
            context["user_profile"] = user_profile

        payload = {
            "course": course,
            "exam_date": exam_date,
            "daily_hours": daily_hours,
            "remaining_days": remaining_days,
            "memory_context": context,
        }
        model_plan, model_error = self.ask_model_json(
            BASE_SYSTEM_PROMPT,
            render(PLAN_PROMPT, payload),
        )
        plan = self._fallback_plan(course, exam_date, daily_hours, context)

        if self._is_usable_model_plan(model_plan, remaining_days, course):
            plan = self._merge_model_plan(plan, model_plan)
            plan["source"] = "llm"
        else:
            plan["source"] = "local_engine"
            plan["model_note"] = model_error or "模型计划重复或结构不完整，已自动切换为本地自适应计划。"

        plan = self.repair_placeholder_topics(plan)
        self.memory.save_plan(PlanRecord(course=course, exam_date=exam_date, plan=plan))
        return plan

    def repair_placeholder_topics(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Repair plans created with an old unset-course textbook placeholder."""
        repaired = dict(plan)
        course = str(repaired.get("course") or "当前课程")
        days = repaired.get("daily_plan", [])
        if not isinstance(days, list):
            return repaired
        repaired_days = [
            LearningPriorityEngine.sanitize_plan_day(course, day, index) or {}
            for index, day in enumerate(days)
            if isinstance(day, dict)
        ]
        repaired["daily_plan"] = repaired_days
        priority = repaired.get("priority_decision", {})
        if isinstance(priority, dict) and repaired_days:
            selected = priority.get("selected", {})
            if isinstance(selected, dict) and "未设置" in str(selected.get("knowledge_point") or ""):
                priority = dict(priority)
                priority["selected"] = {
                    **selected,
                    "title": repaired_days[0].get("knowledge_point"),
                    "knowledge_point": repaired_days[0].get("knowledge_point"),
                    "source": "textbook",
                }
                repaired["priority_decision"] = priority
        return repaired

    def _fallback_plan(
        self,
        course: str,
        exam_date: str,
        daily_hours: float,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        exam_day = parse_date(exam_date)
        start = today()
        total_days = max((exam_day - start).days, 1)
        textbook = self._active_textbook(course, context)
        priority_decision = LearningPriorityEngine(self.memory).decide(
            course=course,
            context=context,
        )
        focus_pool = self._build_focus_pool(course, context, textbook, priority_decision)
        weak_counts = {
            str(item.get("knowledge_point")): int(item.get("count", 1))
            for item in context.get("weak_points", [])
            if item.get("knowledge_point")
        }
        summary_weaknesses = self._summary_weaknesses(context)
        memo_risks = context.get("memo_risks", {}) if isinstance(context.get("memo_risks"), dict) else {}
        poor_status_streak = int(memo_risks.get("poor_status_streak", 0) or 0)
        effective_hours = max(0.5, round(daily_hours * 0.7, 1)) if poor_status_streak >= 2 else daily_hours

        daily_plan: list[dict[str, Any]] = []
        for index in range(total_days):
            current = start + timedelta(days=index)
            days_left = max((exam_day - current).days, 1)
            stage = self._stage_name(days_left, total_days)
            topic, source, chapter = focus_pool[index % len(focus_pool)]
            cycle = index // len(focus_pool) + 1
            angle_pool = self._stage_angles(course, stage)
            angle = angle_pool[index % len(angle_pool)]
            theme = self._unique_theme(topic, angle, cycle)
            tasks = self._tasks_for_day(course, stage, theme, effective_hours, index)
            focus_reason = self._focus_reason(topic, source, weak_counts, summary_weaknesses, stage)

            daily_plan.append(
                {
                    "date": current.isoformat(),
                    "stage": stage,
                    "textbook_name": textbook.get("textbook_name", "默认教材目录"),
                    "chapter": chapter,
                    "knowledge_point": topic,
                    "theme": theme,
                    "tasks": tasks,
                    "estimated_time": self._duration_label(effective_hours),
                    "duration_hours": effective_hours,
                    "focus_reason": focus_reason,
                    "proactive_hint": self._proactive_hint(stage, topic, source, days_left),
                    "checkpoint": self._checkpoint(course, stage, theme, index),
                    "days_to_exam": days_left,
                }
            )

        weak_point_names = list(weak_counts)[:3]
        risks = self._risk_alerts(total_days, daily_hours, weak_point_names, summary_weaknesses)
        if poor_status_streak >= 2:
            risks.insert(0, f"最近连续 {poor_status_streak} 天学习状态较差或吃力，已将每日任务量降低约 30%。")
        return {
            "course": course,
            "exam_date": exam_date,
            "days_left": total_days,
            "textbook_name": textbook.get("textbook_name", "默认教材目录"),
            "textbook_source": textbook.get("source_type", "local_catalog"),
            "textbook_chapters": textbook.get("chapters", []),
            "plan_strategy": "前期基础巩固，中期专题突破，后期冲刺复盘；考前一天仅做轻量回顾。",
            "daily_plan": daily_plan,
            "phases": self._phases(course, total_days),
            "adaptive_reason": self._adaptive_reason(weak_point_names, summary_weaknesses, daily_hours),
            "risk_alerts": risks,
            "proactive_reminders": self._proactive_reminders(course, daily_plan),
            "priority_decision": {
                "selected": priority_decision.get("selected", {}),
                "candidate_count": priority_decision.get("candidate_count", 0),
                "signals": priority_decision.get("signals", []),
            },
        }

    def _build_focus_pool(
        self,
        course: str,
        context: dict[str, Any],
        textbook: dict[str, Any],
        priority_decision: dict[str, Any] | None = None,
    ) -> list[tuple[str, str, str]]:
        textbook_agent = TextbookAgent(memory=self.memory)
        chapters = [str(chapter) for chapter in textbook.get("chapters", []) if str(chapter).strip()]
        decision = priority_decision or LearningPriorityEngine(self.memory).decide(
            course=course,
            context=context,
        )
        pool: list[tuple[str, str, str]] = []
        for candidate in decision.get("candidates", []):
            if not isinstance(candidate, dict):
                continue
            point = str(candidate.get("knowledge_point") or candidate.get("title") or "").strip()
            if not point:
                continue
            source = str(candidate.get("source") or "course")
            if source == "weak_point":
                source = "summary"
            chapter = textbook_agent.match_chapter(course, point, textbook)
            repeat = min(max(int(candidate.get("repeat", 1) or 1), 1), 3)
            pool.extend((point, source, chapter) for _ in range(repeat))

        for item in self._summary_weaknesses(context):
            point = LearningPriorityEngine.normalize_focus(course, item)
            entry = (point, "summary", textbook_agent.match_chapter(course, point, textbook))
            if entry not in pool:
                pool.append(entry)

        if chapters:
            pool.extend((chapter, "textbook", chapter) for chapter in chapters)
        else:
            topics = next(
                (items for key, items in COURSE_TOPICS.items() if key in course or course in key),
                GENERIC_TOPICS,
            )
            pool.extend((topic, "course", topic) for topic in topics)
        return pool or [("课程核心内容", "course", "课程核心内容")]

    def _active_textbook(self, course: str, context: dict[str, Any]) -> dict[str, Any]:
        textbook_agent = TextbookAgent(memory=self.memory)
        selected = context.get("selected_textbook")
        if isinstance(selected, dict) and self._same_course(course, selected.get("course", "")):
            return selected
        return textbook_agent.default_textbook(course)

    def _summary_weaknesses(self, context: dict[str, Any]) -> list[str]:
        weaknesses: list[str] = []
        for memo in context.get("recent_learning_memos", []):
            if not isinstance(memo, dict):
                continue
            for field in ("weak_points", "blockers", "unfinished_tasks", "tomorrow_focus"):
                for text in self._split_memo_points(memo.get(field)):
                    if text and text not in weaknesses:
                        weaknesses.append(text)
                    if len(weaknesses) == 5:
                        return weaknesses
        for record in reversed(context.get("recent_study_records", [])):
            problems = record.get("problems", [])
            if isinstance(problems, str):
                problems = [problems]
            for problem in problems:
                text = str(problem).strip()
                if text and text not in weaknesses:
                    weaknesses.append(text)
                if len(weaknesses) == 3:
                    return weaknesses
        return weaknesses

    @staticmethod
    def _split_memo_points(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        text = str(value or "").strip()
        if not text:
            return []
        for separator in ("，", "、", "；", ";", "\n"):
            text = text.replace(separator, ",")
        return [item.strip() for item in text.split(",") if item.strip()]

    def _stage_name(self, days_left: int, total_days: int) -> str:
        if days_left <= 1:
            return "轻量复盘"
        if total_days <= 7:
            return "冲刺复盘" if days_left <= 3 else "专题突破"
        rush_window = max(2, ceil(total_days * 0.2))
        breakthrough_window = max(4, ceil(total_days * 0.6))
        if days_left <= rush_window:
            return "冲刺复盘"
        if days_left <= breakthrough_window:
            return "专题突破"
        return "基础巩固"

    def _unique_theme(self, topic: str, angle: str, cycle: int) -> str:
        suffix = f"（第 {cycle} 轮）" if cycle > 1 else ""
        return f"{topic}：{angle}{suffix}"

    @staticmethod
    def _stage_angles(course: str, stage: str) -> list[str]:
        if course == "大学英语":
            return ENGLISH_STAGE_ANGLES[stage]
        if course in {"Python程序设计", "数据结构"}:
            return PROGRAMMING_STAGE_ANGLES[stage]
        return STAGE_ANGLES[stage]

    def _tasks_for_day(
        self, course: str, stage: str, theme: str, daily_hours: float, index: int
    ) -> list[str]:
        if course == "大学英语":
            tasks = self._english_tasks(stage, theme, daily_hours, index)
            return self._vary_daily_tasks(course, theme, tasks, index)
        if course in {"Python程序设计", "数据结构"}:
            tasks = self._programming_tasks(stage, theme, daily_hours, index)
            return self._vary_daily_tasks(course, theme, tasks, index)

        minutes = max(int(daily_hours * 60), 30)
        concept_minutes = max(10, round(minutes * 0.25 / 5) * 5)
        practice_minutes = max(10, round(minutes * 0.5 / 5) * 5)
        review_minutes = max(10, minutes - concept_minutes - practice_minutes)
        question_count = max(3, min(30, round(daily_hours * 5)))
        set_number = index + 1

        math_variants = {
            "基础巩固": [
                [
                    f"用 {concept_minutes} 分钟为“{theme}”画概念关系图，标出适用条件与反例",
                    f"拆解 2 道对应例题，逐步写出每一步所依据的定义或公式（训练组 {set_number}）",
                    f"完成 {question_count} 道由易到难的基础题，并把首个卡点写入复盘记录",
                ],
                [
                    f"不看答案写出“{theme}”的定义、成立条件和一个反例，再对照教材订正",
                    f"从教材中选 3 道不同入口的例题，分别标记已知条件、目标量和首个关键变形",
                    f"完成第 {set_number} 组基础变式题 {question_count} 道，按符号、条件、步骤三类检查错误",
                ],
                [
                    f"用 {concept_minutes} 分钟把“{theme}”与前一章节连接成一页知识链",
                    f"口述 2 种常见解法并各完成 1 道代表题，比较适用范围与计算成本",
                    f"完成 {question_count} 道基础迁移题，最后独立讲解一道最容易混淆的题",
                ],
            ],
            "专题突破": [
                [
                    f"限时 {practice_minutes} 分钟完成“{theme}”专项混合题 {question_count} 道",
                    f"回看本专题历史薄弱记录，独立重做代表题并比较两次解题路径（组 {set_number}）",
                    f"用 {review_minutes} 分钟整理题型识别线索、关键步骤和一个易错边界条件",
                ],
                [
                    f"从“{theme}”中选 3 类典型题，各写出识别信号后再开始计算",
                    f"完成第 {set_number} 组变式训练，遇错时只回退到第一处不确定步骤并重新推导",
                    f"把今天的错误改写成 3 条可检查规则，并用一道新题验证规则是否有效",
                ],
                [
                    f"用 {practice_minutes} 分钟完成第 {set_number} 组“{theme}”跨章节综合题，标记每题调用的知识模块",
                    f"对比两道外形相似但方法不同的题，写清决定解法的条件差异",
                    f"重做最慢的一题并压缩步骤，记录下一次应在何处更快作出判断",
                ],
            ],
            "冲刺复盘": [
                [
                    f"按考试节奏完成第 {set_number} 组限时训练，预留最后 10% 时间检查",
                    f"只重做“{theme}”相关失分题，分别标记知识漏洞、方法选择或计算失误",
                    f"用 {review_minutes} 分钟更新考前清单，删除已掌握项并保留不超过 3 个风险点",
                ],
                [
                    f"限时完成一组“{theme}”高频题，记录每题开始作答和完成的时间",
                    f"对所有失分题做一次无答案订正，并写出可在考场执行的检查动作",
                    f"抽查 3 个易混条件和 2 个关键结论，不能立即回忆的加入明日清单",
                ],
                [
                    f"完成第 {set_number} 轮综合模拟中的“{theme}”部分，不中途查资料",
                    f"按会做但算错、方法选错、知识空缺三类压缩失分原因",
                    f"重新完成最高损失的一题，并把解题路径压缩为 4 步以内",
                ],
            ],
        }
        if stage in math_variants:
            variants = math_variants[stage]
            return self._vary_daily_tasks(course, theme, variants[index % len(variants)], index)
        tasks = [
            f"浏览“{theme}”一页清单，仅回忆核心公式、定义条件和答题顺序",
            "重做 2 道最典型失分题，确认失分触发条件，不再扩展新题",
            "检查考试用品与时间安排，提前结束学习并保证充足睡眠",
        ]
        return self._vary_daily_tasks(course, theme, tasks, index)

    def _vary_daily_tasks(
        self, course: str, theme: str, tasks: list[str], index: int
    ) -> list[str]:
        """Give each day a distinct practice method and a checkable output."""
        result = [str(task).strip() for task in tasks if str(task).strip()]
        if not result:
            return result

        method_groups = {
            "english": [
                "先独立作答，再回到原文核对",
                "先口头预测，再用材料验证",
                "分段计时完成，并记录每段用时",
                "先遮住笔记主动回忆，再订正",
                "先找反例或干扰项，再确认答案",
            ],
            "programming": [
                "先预测运行结果，再执行验证",
                "先写测试，再完成实现",
                "从最小失败案例开始调试",
                "先手动跟踪状态，再运行代码",
                "先实现主流程，再补边界输入",
            ],
            "math": [
                "先写适用条件，再开始计算",
                "先独立推导，再对照例题",
                "先识别题型，再限时作答",
                "先用反例检查条件，再完成变式",
                "先口述解题路径，再落笔计算",
            ],
        }
        group = "english" if course == "大学英语" else "programming" if course in {"Python程序设计", "数据结构"} else "math"
        method = method_groups[group][index % len(method_groups[group])]
        result[0] = f"训练方式：{method}。{result[0]}"

        if group == "english":
            skill = self._english_skill(theme)
            outputs = {
                "vocabulary": ["一组语境词卡", "四个原创例句", "一张易混词对照表", "一次遮挡回忆记录", "一段主题词汇输出"],
                "grammar": ["一张句子结构标注", "三组错句订正", "两条判断规则", "一组易混句对照", "一次无提示自测"],
                "reading": ["一张题目与证据句对照表", "一份四句摘要", "一张干扰项分析表", "一段六十秒口头复述", "一份阅读用时记录"],
                "listening": ["一份关键词听写", "一段口头复述", "一张同义替换表", "三句精听订正", "一份漏听信号清单"],
                "writing": ["一份三层提纲", "一个修改前后段落", "一张连接表达清单", "一份自查记录", "一个限时成稿"],
                "translation": ["一份意群划分标注", "三处表达差异说明", "两组回译结果", "一张语序订正表", "一份限时译文"],
                "integrated": ["一份关键词与主旨记录", "一段口头复述", "一个短段落输出", "一张语言卡点清单", "一次输入输出自评"],
            }[skill]
        elif group == "programming":
            outputs = ["一个可运行的最小实现", "三条边界测试结果", "一份失败原因记录", "一张状态变化表", "一版完成小范围重构的代码"]
        else:
            outputs = ["一页条件与反例清单", "一份完整步骤订正", "一张题型识别卡", "一组错因分类记录", "一道无提示讲解稿"]
        result[-1] = f"{result[-1]}；任务产出：{outputs[index % len(outputs)]}。"
        return result

    @staticmethod
    def _english_skill(theme: str) -> str:
        if any(word in theme for word in ("词汇", "单词", "熟词")):
            return "vocabulary"
        if any(word in theme for word in ("听力", "听辨")):
            return "listening"
        if any(word in theme for word in ("阅读", "段落", "主旨", "推断")):
            return "reading"
        if any(word in theme for word in ("写作", "作文", "论证")):
            return "writing"
        if any(word in theme for word in ("翻译", "汉译英", "英译汉")):
            return "translation"
        if any(word in theme for word in ("语法", "句", "从句", "结构")):
            return "grammar"
        return "integrated"

    def _english_tasks(
        self, stage: str, theme: str, daily_hours: float, index: int
    ) -> list[str]:
        minutes = max(int(daily_hours * 60), 30)
        main_minutes = max(15, round(minutes * 0.5 / 5) * 5)
        review_minutes = max(10, round(minutes * 0.2 / 5) * 5)
        set_number = index + 1
        skill = self._english_skill(theme)

        foundation = {
            "vocabulary": [
                f"从教材短文中找出 8 个与“{theme}”相关的词，先根据上下文猜义再查证",
                "为每个词记录发音、一个常见搭配和原文例句，不孤立抄写词义",
                f"用其中 4 个词各造一句与校园生活有关的句子，并在 {review_minutes} 分钟后遮住释义回忆",
            ],
            "grammar": [
                f"从“{theme}”选 6 个句子，划分主干、从句和修饰成分",
                "把 3 个长句改写为两个短句，再还原并检查连接词和指代",
                f"完成第 {set_number} 组语法纠错 6 题，把错误归到成分、时态或连接关系",
            ],
            "reading": [
                f"用 {main_minutes} 分钟精读 1 篇与“{theme}”对应的短文，先写一句主旨",
                "为每段圈出主题句和两处定位词，并写出段落之间的关系",
                "完成 4 道理解题，每道都在原文中标出证据句，不凭印象选答案",
            ],
            "listening": [
                f"选 2-3 分钟与“{theme}”相关的音频，第一遍只记场景、人物和主旨",
                "第二遍补记关键词与数字，精听其中 3 句并核对连读或弱读",
                "跟读 2 遍后用 3 句英文复述内容，记录一个没有听出的表达",
            ],
            "writing": [
                f"围绕“{theme}”列出观点、理由和例子，形成一个三层提纲",
                "根据提纲写 100-120 词短段落，至少使用 3 个连接表达",
                "按主旨清晰、句式准确、词汇重复三项自查并完成一次改写",
            ],
            "translation": [
                f"从“{theme}”选 5 个句子，先按意群划分主干和修饰成分",
                "独立翻译后对照参考，标记词义选择、语序和搭配三类差异",
                "挑 2 句做反向翻译，确认修改后的表达能够主动输出",
            ],
            "integrated": [
                f"阅读一段与“{theme}”相关的材料，提取 5 个关键词和一句主旨",
                "朗读材料并复述核心信息，记录一个发音或句式卡点",
                "用 80 词写下自己的观点，检查词汇、语法和衔接各一遍",
            ],
        }
        breakthrough = {
            "vocabulary": [
                f"限时 {main_minutes} 分钟完成第 {set_number} 组语境选词与同义替换",
                "把错词按搭配不熟、词义混淆、语境判断错误分类并补一个例句",
                "用 6 个目标词写一个 80 词主题段落，检查是否真正用对而非只会认词",
            ],
            "grammar": [
                f"限时完成“{theme}”混合辨析 10 题，先标出每题判断依据",
                "重写所有错句，并解释关系词、时态或句子成分为何需要改变",
                "自己编写 3 组易混句交替测试，确认能从语境和结构作出判断",
            ],
            "reading": [
                f"限时 {main_minutes} 分钟完成 1 篇阅读，分别记录主旨题和细节题用时",
                "为每个答案标出证据句，并解释一个错误选项是如何干扰的",
                "不看原文写 4 句摘要，再回文检查是否加入了没有依据的信息",
            ],
            "listening": [
                f"按考试速度完成第 {set_number} 组听力，第一遍只作答不暂停",
                "对失分片段做逐句精听，整理同义替换、数字和转折信号",
                "跟读最难的 4 句并口头复述，确认能从声音直接连接到意思",
            ],
            "writing": [
                f"用 5 分钟完成“{theme}”提纲，再限时写一篇 120-150 词短文",
                "圈出重复词、空泛理由和过长句，各完成至少一处替换或拆分",
                "用阅卷视角检查任务回应、段落衔接和语言准确性并重写结尾",
            ],
            "translation": [
                f"限时翻译“{theme}”相关段落，先划意群再落笔，不逐词直译",
                "对照参考表达，找出 3 处搭配或语序差异并说明修改理由",
                "隔 10 分钟重新翻译最难的 2 句，检验修改是否已经内化",
            ],
            "integrated": [
                f"用 {main_minutes} 分钟完成一组读写结合任务，先提取材料观点",
                "整理 5 个可复用表达，并区分正式写作与口语使用场景",
                "用英文复述材料并写一段回应，记录最影响表达的一个卡点",
            ],
        }
        sprint = {
            "vocabulary": [
                f"完成第 {set_number} 组高频词语境测试，不看词表主动回忆词义和搭配",
                "只复习本轮答错或反应超过 5 秒的词，并补充原句语境",
                "随机抽取 8 个词做中英互译和一句话输出，清除仍不会用的词",
            ],
            "grammar": [
                f"限时完成第 {set_number} 组语法与长难句综合题，逐题标出结构依据",
                "重做错题并把误判点压缩为不超过 3 条考场检查规则",
                "快速拆解 5 个长句主干，确保不因修饰成分干扰句意判断",
            ],
            "reading": [
                f"按考试节奏完成第 {set_number} 篇阅读，预留 2 分钟核对证据",
                "只复盘错误题：写出证据位置、误选原因和下一次排除动作",
                "用 3 分钟口述全文结构与作者态度，检查是否真正理解而非只对答案",
            ],
            "listening": [
                f"完整完成第 {set_number} 组听力模拟，中途不暂停也不回放",
                "回听失分片段，记录漏听信号与对应的同义替换表达",
                "精听并跟读最难的 3 句，最后复述该段主旨和关键细节",
            ],
            "writing": [
                f"按考试时限完成第 {set_number} 篇作文，严格控制审题、提纲和成文时间",
                "用检查表修正跑题、段落失衡、重复词和语法错误",
                "背离原文重写最弱的一段，确保观点、理由和例子形成闭环",
            ],
            "translation": [
                f"按考试时限完成第 {set_number} 组翻译，不逐词停顿",
                "标记漏译、搭配和语序问题，优先修复影响意思的错误",
                "重译 3 个失分句并朗读，确认表达自然且结构完整",
            ],
            "integrated": [
                f"完成第 {set_number} 组英语综合模拟，记录各技能实际用时",
                "只复盘影响得分最大的 3 个问题，不再扩展新的学习材料",
                "进行一次短口述和短写作输出，检查高频词与核心句式是否可主动使用",
            ],
        }
        if stage == "基础巩固":
            return foundation[skill]
        if stage == "专题突破":
            return breakthrough[skill]
        if stage == "冲刺复盘":
            return sprint[skill]
        return [
            f"用 10 分钟回忆“{theme}”中的高频词、搭配或关键表达，不学习新词表",
            "轻量完成一小段阅读或听力，只核对主旨和最熟悉的题型",
            "整理考试用品与作息，停止高强度训练并保证睡眠",
        ]

    def _programming_tasks(
        self, stage: str, theme: str, daily_hours: float, index: int
    ) -> list[str]:
        minutes = max(int(daily_hours * 60), 30)
        main_minutes = max(20, round(minutes * 0.55 / 5) * 5)
        set_number = index + 1
        if stage == "基础巩固":
            return [
                f"阅读“{theme}”的最小示例，手动跟踪变量、输入和输出",
                f"不复制示例，独立实现第 {set_number} 个最小程序并为关键分支添加测试",
                "修改一个输入或边界条件，预测结果后运行验证并记录差异",
            ]
        if stage == "专题突破":
            return [
                f"限时 {main_minutes} 分钟独立完成“{theme}”的核心实现",
                "为正常、边界和异常输入各设计一个测试，定位首个失败原因",
                "比较两种实现的可读性与复杂度，重构一处重复或易错逻辑",
            ]
        if stage == "冲刺复盘":
            return [
                f"完成第 {set_number} 组限时编程题，不查资料并记录卡住的位置",
                "修复历史错例，按边界、类型、状态更新和接口使用分类",
                "口述核心算法或程序流程，再用一个新输入验证实现",
            ]
        return [
            f"浏览“{theme}”的接口和易错边界清单，不开始新项目",
            "手写一个最小代码片段并用两个测试确认结果",
            "整理开发环境与考试安排，提前结束高强度练习",
        ]

    def _focus_reason(
        self,
        topic: str,
        source: str,
        weak_counts: dict[str, int],
        summary_weaknesses: list[str],
        stage: str,
    ) -> str:
        if source == "summary":
            return f"学习备忘录中“{topic}”出现 {weak_counts.get(topic, 1)} 次，已提高安排权重并安排针对性修复。"
        if source == "memo_priority":
            return f"昨天的学习备忘录把“{topic}”设为明日最高优先级，因此今天先完成该内容。"
        if source == "memo_unfinished":
            return f"昨天的学习备忘录中“{topic}”尚未完成，因此今天优先续做，避免任务继续积压。"
        if source == "memo_weak":
            return f"昨天的学习备忘录中记录了“{topic}”仍不稳定，因此今天优先安排该内容。"
        if source == "memo_blocker":
            return f"昨天的学习备忘录把“{topic}”记录为具体卡点，今天先用针对性练习解除阻塞。"
        if source == "memo_focus":
            return f"昨天的学习备忘录将“{topic}”设为明日补强内容，因此已提前安排。"
        if source == "repeated_unfinished":
            return f"“{topic}”已连续多天未完成，Agent 已提高优先级并拆入近期计划。"
        if source == "feedback_difficult":
            return f"你刚刚反馈“{topic}”仍有困难，因此先安排基础补强，再继续原计划。"
        if source == "feedback_time_short":
            return f"你刚刚反馈时间不足，因此优先保留“{topic}”并控制为轻量任务。"
        if source == "profile":
            profile = self.memory.user_profile() or {}
            level = profile.get("level", "未填写")
            return f"你的学习画像显示基础水平为{level}，且自评薄弱点包含“{topic}”，因此优先安排。"
        if source == "textbook":
            return f"依据当前教材章节“{topic}”安排，确保复习节奏围绕真实目录推进。"
        if stage == "轻量复盘":
            return "考试前一天控制认知负荷，以稳定状态和减少低级失误为主。"
        return f"按考试倒计时进入{stage}阶段，覆盖课程高频模块并保持复习连续性。"

    def _checkpoint(self, course: str, stage: str, theme: str, index: int = 0) -> str:
        if course == "大学英语":
            skill = self._english_skill(theme)
            checkpoints = {
                "vocabulary": "能在语境中解释目标词，并正确使用至少 3 个词完成自己的句子。",
                "grammar": "能划出句子主干并说明连接词、时态或从句成分的判断依据。",
                "reading": "每道题都能指出原文证据，并说明错误选项为何不成立。",
                "listening": "能复述主旨和两个关键细节，并识别至少一处同义替换。",
                "writing": "文章回应题目、段落结构完整，且完成一次基于检查表的修改。",
                "translation": "译文意思完整、语序自然，并能解释两处关键表达选择。",
                "integrated": "完成一次输入到输出闭环，并明确记录一个仍需补强的语言点。",
            }
            evidence = [
                "并保留一份可检查的标注或订正记录。",
                "并能用 60 秒口头说明自己的判断过程。",
                "并能在一组新材料中再次完成同类判断。",
                "并把错误压缩成两条下次可执行的规则。",
                "并记录本次用时与最慢的一个环节。",
            ][index % 5]
            return f"{checkpoints[skill]}{evidence}"
        if course in {"Python程序设计", "数据结构"}:
            evidence = ["保存最小实现", "保留测试结果", "记录首个失败原因", "说明一次状态变化", "完成一次小范围重构"][index % 5]
            return f"能独立写出核心实现，并用正常、边界和异常输入验证结果；{evidence}。"
        if stage == "基础巩固":
            return f"能不看资料讲清“{theme}”的适用条件，并独立完成一道基础变式。"
        if stage == "专题突破":
            return "能在 30 秒内识别题型，说明选用方法，并避免今天记录的错误路径。"
        if stage == "冲刺复盘":
            return "限时完成率达到 80%，且同类题不再因相同原因失分。"
        return "清单已过一遍，风险点不超过 3 个，情绪与作息保持稳定。"

    def _proactive_hint(
        self, stage: str, topic: str, source: str, days_left: int
    ) -> str:
        if source == "summary" or source.startswith("memo_"):
            return f"这是近期总结中的卡点，建议今天完成后立刻记录“{topic}”是否已解决。"
        if source == "profile":
            return f"这是你初始化画像中的自评薄弱点，完成后建议更新学习备忘录，方便我继续调整权重。"
        if source == "textbook":
            return f"学习前先浏览教材“{topic}”目录和例题，再开始当天训练。"
        if days_left <= 7:
            return "今天结束前记录限时完成率与失分原因，明日计划将优先处理未清零项。"
        if stage == "基础巩固":
            return "若概念检查点未通过，明天先延续 15 分钟，不急于扩展新章节。"
        return "晚上用一分钟记录完成度，Agent 会据此调整下一次复习重点。"

    def _duration_label(self, daily_hours: float) -> str:
        minutes = int(daily_hours * 60)
        if minutes % 60 == 0:
            return f"{minutes // 60}小时"
        return f"{minutes // 60}小时{minutes % 60}分钟" if minutes >= 60 else f"{minutes}分钟"

    def _phases(self, course: str, total_days: int) -> list[dict[str, str]]:
        rush_days = max(2, ceil(total_days * 0.2))
        middle_days = max(1, ceil(total_days * 0.4))
        if course == "大学英语":
            return [
                {
                    "name": "基础巩固",
                    "range": "倒计时前段",
                    "strategy": "按水平巩固词汇、语法和长难句，把新词放进阅读、听力和例句语境中学习。",
                },
                {
                    "name": "专题突破",
                    "range": f"约 {middle_days} 天",
                    "strategy": "轮换阅读、听力、翻译和写作专项，要求定位证据、分析错误并完成主动输出。",
                },
                {
                    "name": "冲刺与轻量复盘",
                    "range": f"最后约 {rush_days} 天",
                    "strategy": "按考试节奏完成整组训练，只复盘真实失分点；考前一天停止扩展新材料。",
                },
            ]
        if course in {"Python程序设计", "数据结构"}:
            return [
                {
                    "name": "基础巩固",
                    "range": "倒计时前段",
                    "strategy": "通过代码跟踪、最小实现和边界测试巩固核心概念。",
                },
                {
                    "name": "专题突破",
                    "range": f"约 {middle_days} 天",
                    "strategy": "围绕实现、调试和复杂度比较完成专题任务，每次都用测试验证。",
                },
                {
                    "name": "冲刺与轻量复盘",
                    "range": f"最后约 {rush_days} 天",
                    "strategy": "进行限时编程和历史错例修复，考前只回顾接口与易错边界。",
                },
            ]
        return [
            {
                "name": "基础巩固",
                "range": "倒计时前段",
                "strategy": "梳理概念、公式条件和基础例题，先补知识结构再追求题量。",
            },
            {
                "name": "专题突破",
                "range": f"约 {middle_days} 天",
                "strategy": "优先训练高频薄弱知识点与典型题型，每个专题形成方法卡。",
            },
            {
                "name": "冲刺与轻量复盘",
                "range": f"最后约 {rush_days} 天",
                "strategy": "限时训练、薄弱点清零和查漏补缺；考前一天停止扩展新题。",
            },
        ]

    def _adaptive_reason(
        self, weak_points: list[str], summary_weaknesses: list[str], daily_hours: float
    ) -> str:
        evidence = []
        if weak_points:
            evidence.append(f"高频薄弱点：{'、'.join(weak_points)}")
        if summary_weaknesses:
            evidence.append(f"近期薄弱项：{'、'.join(summary_weaknesses)}")
        basis = "；".join(evidence) or "当前暂无历史薄弱记录，先按课程高频模块建立基线"
        return f"计划依据为{basis}；每日任务量已按 {self._duration_label(daily_hours)} 控制。"

    def _risk_alerts(
        self,
        total_days: int,
        daily_hours: float,
        weak_points: list[str],
        summary_weaknesses: list[str],
    ) -> list[str]:
        alerts: list[str] = []
        if total_days <= 7:
            alerts.append("距离考试不足 7 天：减少新内容扩张，优先薄弱点复盘、限时训练和高频考点。")
        if daily_hours < 1:
            alerts.append("每日时间少于 1 小时：计划已压缩题量，请优先完成每张卡片的前两项任务。")
        if len(weak_points) >= 3:
            alerts.append(f"薄弱点较分散：先处理 {'、'.join(weak_points[:3])}，避免同时铺开过多专题。")
        if summary_weaknesses:
            alerts.append("近期学习备忘录仍有未解决问题：完成当天任务后应更新记录，供次日计划继续调整。")
        return alerts or ["当前未发现明显风险；每晚记录完成度和新卡点，下一轮计划将据此调整。"]

    def _proactive_reminders(
        self, course: str, daily_plan: list[dict[str, Any]]
    ) -> list[dict[str, str]]:
        if not daily_plan:
            return []
        first = daily_plan[0]
        reminders = [
            {
                "time": f"{first['date']} 08:00",
                "title": "今日计划确认",
                "message": f"今天进入{first['stage']}，先确认是否能留出 {first['estimated_time']}。",
            },
            {
                "time": f"{first['date']} 21:30",
                "title": "晚上复盘",
                "message": "记录完成度、新卡点和最需要补强的知识点，后续计划会据此调整重点。",
            },
        ]
        if len(daily_plan) > 1:
            final_message = (
                "停止扩展新材料，只回看高频词、典型失分题和常用表达，保持正常作息。"
                if course == "大学英语"
                else "停止扩展新题，只看公式清单、典型失分题和易混条件，保持正常作息。"
            )
            reminders.append(
                {
                    "time": f"{daily_plan[-1]['date']} 20:30",
                    "title": "考前减负提醒",
                    "message": final_message,
                }
            )
        return reminders

    def _merge_model_plan(
        self, fallback: dict[str, Any], model_plan: dict[str, Any]
    ) -> dict[str, Any]:
        merged = {**fallback, **model_plan}
        merged_days: list[dict[str, Any]] = []
        course = str(fallback.get("course") or "")
        for index, (local_day, model_day) in enumerate(zip(fallback["daily_plan"], model_plan["daily_plan"])):
            day = {**local_day, **model_day}
            model_tasks = [str(task).strip() for task in model_day["tasks"] if str(task).strip()]
            day["tasks"] = self._vary_daily_tasks(
                course,
                str(day.get("theme") or local_day.get("theme") or ""),
                model_tasks,
                index,
            )
            if str(local_day.get("focus_reason", "")).startswith("昨天的学习备忘录"):
                day["knowledge_point"] = local_day["knowledge_point"]
                day["theme"] = local_day["theme"]
                day["focus_reason"] = local_day["focus_reason"]
                day["proactive_hint"] = local_day["proactive_hint"]
            merged_days.append(day)
        merged["daily_plan"] = merged_days
        return merged

    def _is_usable_model_plan(
        self, model_plan: Any, expected_days: int, course: str = ""
    ) -> bool:
        if not isinstance(model_plan, dict):
            return False
        days = model_plan.get("daily_plan")
        if not isinstance(days, list) or len(days) != expected_days:
            return False

        themes: list[str] = []
        task_signatures: list[tuple[str, ...]] = []
        for day in days:
            if not isinstance(day, dict):
                return False
            theme = str(day.get("theme", "")).strip()
            tasks = day.get("tasks")
            if not theme or not day.get("stage") or not isinstance(tasks, list) or len(tasks) < 3:
                return False
            normalized_tasks = tuple(str(task).strip() for task in tasks if str(task).strip())
            if len(normalized_tasks) < 3:
                return False
            themes.append(theme.casefold())
            task_signatures.append(normalized_tasks)

        if course == "大学英语":
            english_text = " ".join(
                [str(day.get("theme", "")) for day in days]
                + [str(task) for day in days for task in day.get("tasks", [])]
                + [str(model_plan.get("plan_strategy", ""))]
                + [str(phase.get("strategy", "")) for phase in model_plan.get("phases", []) if isinstance(phase, dict)]
            )
            if any(term in english_text for term in ("公式", "求导", "积分", "矩阵", "行列式")):
                return False

        return len(set(themes)) == len(themes) and len(set(task_signatures)) == len(task_signatures)

    def _same_course(self, left: Any, right: Any) -> bool:
        left_text = str(left or "").strip()
        right_text = str(right or "").strip()
        return bool(
            left_text
            and right_text
            and (left_text == right_text or left_text in right_text or right_text in left_text)
        )

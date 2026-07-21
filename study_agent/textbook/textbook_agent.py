from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from study_agent.config import settings
from study_agent.textbook.open_library_client import search_open_library_books


DEFAULT_COURSES = ["高等数学", "大学英语", "Python程序设计", "线性代数", "概率论与数理统计"]


class TextbookAgent:
    """Textbook metadata layer backed by a local catalog and Open Library search."""

    def __init__(self, memory: Any | None = None, catalog_path: Path | None = None) -> None:
        self.memory = memory
        self.catalog_path = catalog_path or settings.data_dir / "textbook_catalog.json"

    def load_catalog(self) -> list[dict[str, Any]]:
        try:
            with self.catalog_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (FileNotFoundError, json.JSONDecodeError):
            return []
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    def local_textbooks(self, course: str | None = None) -> list[dict[str, Any]]:
        catalog = self.load_catalog()
        if not course:
            return catalog
        return [item for item in catalog if self._same_course(course, str(item.get("course", "")))]

    def default_textbook(self, course: str) -> dict[str, Any]:
        matches = self.local_textbooks(course)
        if matches:
            return matches[0]
        return {
            "course": course,
            "textbook_name": f"{course} 默认复习目录",
            "publisher_or_source": "Study Agent 本地目录",
            "chapters": [f"{course} 核心概念", f"{course} 高频题型", f"{course} 综合复盘"],
            "suitable_for": "课程复习",
            "difficulty": "一般",
            "tags": [course],
            "source_type": "local_catalog",
        }

    def search_public_books(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        return search_open_library_books(query, limit)

    def recommend_textbooks(
        self,
        course: str,
        goal: str,
        level: str,
        exam_date: Any = None,
        user_profile: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        user_profile = user_profile or self._memory_user_profile()
        days_left = self._days_left(exam_date)
        weak_points = self._profile_weak_points(user_profile) + self._memory_weak_points()
        candidates = self.local_textbooks(course) or [self.default_textbook(course)]
        recommendations: list[dict[str, Any]] = []

        for index, textbook in enumerate(candidates):
            chapters = list(textbook.get("chapters") or [])
            matched_chapters = self._matched_chapters(chapters, weak_points)
            if not matched_chapters:
                matched_chapters = self._priority_chapters(course, chapters, days_left, level)

            reason_bits = [
                f"与“{course}”课程匹配，章节体系适合{goal}。",
                f"当前基础水平为{level}，建议按目录逐章建立复习闭环。",
            ]
            if user_profile:
                reason_bits.append(
                    f"你的画像显示年级为{user_profile.get('grade', '未填写')}，方向为{user_profile.get('major_direction', '未填写')}，目标是{user_profile.get('learning_goal', goal)}。"
                )
            if days_left is not None and days_left <= 10:
                reason_bits.append("考试时间较近，应优先处理高频章节、薄弱点复盘和限时训练。")
            if weak_points:
                reason_bits.append(f"记忆中心识别到薄弱点：{'、'.join(weak_points[:3])}。")

            recommendations.append(
                {
                    **textbook,
                    "textbook_name": textbook.get("textbook_name") or textbook.get("title") or "未命名教材",
                    "recommend_reason": " ".join(reason_bits),
                    "suitable_for": textbook.get("suitable_for", goal),
                    "suggested_usage": self._suggested_usage(goal, level, days_left, matched_chapters),
                    "priority": "high" if index == 0 else "medium",
                    "matched_chapters": matched_chapters[:5],
                }
            )
        return recommendations

    def make_uploaded_outline(
        self, course: str, textbook_name: str, outline_text: str
    ) -> dict[str, Any]:
        chapters = [
            line.strip(" \t\r\n-•0123456789.、")
            for line in outline_text.splitlines()
            if line.strip()
        ]
        unique_chapters: list[str] = []
        for chapter in chapters:
            if chapter and chapter not in unique_chapters:
                unique_chapters.append(chapter)
        return {
            "course": course,
            "textbook_name": textbook_name.strip() or f"{course} 自定义目录",
            "publisher_or_source": "用户上传目录",
            "chapters": unique_chapters[:40],
            "suitable_for": "基于自有教材目录复习",
            "difficulty": "按用户教材",
            "tags": [course, "用户目录"],
            "source_type": "user_uploaded_outline",
            "recommend_reason": "用户上传了教材目录，后续计划将优先围绕这些章节安排。",
            "suggested_usage": "先按章节顺序建立知识框架，再结合学习备忘录调整优先级。",
            "priority": "high",
            "matched_chapters": unique_chapters[:5],
        }

    def match_chapter(self, course: str, knowledge_text: str, textbook: dict[str, Any] | None = None) -> str:
        active = textbook or self.default_textbook(course)
        if not self._same_course(course, str(active.get("course", ""))):
            active = self.default_textbook(course)
        chapters = list(active.get("chapters") or [])
        if not chapters:
            return ""

        text = knowledge_text.lower().strip()
        semantic_match = self._semantic_chapter(course, text, chapters)
        if semantic_match:
            return semantic_match
        for chapter in chapters:
            chapter_text = str(chapter)
            if chapter_text and (chapter_text.lower() in text or text in chapter_text.lower()):
                return chapter_text
        for chapter in chapters:
            if any(token and token in str(chapter) for token in self._topic_tokens(knowledge_text)):
                return str(chapter)
        return str(chapters[0])

    @staticmethod
    def _semantic_chapter(course: str, text: str, chapters: list[Any]) -> str:
        """Match common learning language before falling back to fuzzy tokens."""
        aliases: list[tuple[str, tuple[str, ...]]] = []
        if course == "大学英语":
            aliases = [
                ("长难句分析", ("长难句", "句子主干", "修饰成分", "句子结构", "从句", "关系词")),
                ("阅读理解", ("阅读", "定位", "主旨", "细节题", "推断题", "证据句", "干扰项")),
                ("听力", ("听力", "精听", "听辨", "连读", "弱读")),
                ("翻译", ("翻译", "汉译英", "英译汉")),
                ("写作", ("写作", "作文", "段落输出", "论证")),
                ("语法", ("语法", "时态", "语态", "主谓一致", "where", "which", "who", "whom", "whose", "关系代词", "关系副词")),
                ("词汇", ("词汇", "单词", "搭配", "熟词生义")),
            ]
        elif course == "Python程序设计":
            aliases = [
                ("循环结构", ("循环", "range", "迭代")),
                ("条件判断", ("条件", "if", "elif", "分支")),
                ("异常处理", ("异常", "报错", "try", "except")),
                ("文件处理", ("文件", "读取", "写入")),
                ("函数", ("函数", "参数", "返回值", "作用域")),
                ("数据类型", ("类型", "列表", "字典", "元组", "字符串")),
            ]

        available = {str(chapter): str(chapter) for chapter in chapters}
        for chapter_name, markers in aliases:
            if chapter_name in available and any(marker in text for marker in markers):
                return available[chapter_name]
        return ""

    def _memory_weak_points(self) -> list[str]:
        if not self.memory:
            return []
        try:
            return [
                str(item.get("knowledge_point"))
                for item in self.memory.weak_points(top_k=5)
                if item.get("knowledge_point")
            ]
        except Exception:
            return []

    def _memory_user_profile(self) -> dict[str, Any] | None:
        if not self.memory:
            return None
        try:
            return self.memory.user_profile()
        except Exception:
            return None

    def _profile_weak_points(self, user_profile: dict[str, Any] | None) -> list[str]:
        if not user_profile:
            return []
        values = user_profile.get("weak_points", [])
        if isinstance(values, str):
            values = [values]
        return [str(value).strip() for value in values if str(value).strip()]

    def _matched_chapters(self, chapters: list[str], weak_points: list[str]) -> list[str]:
        result: list[str] = []
        for weak in weak_points:
            for chapter in chapters:
                if any(token and token in chapter for token in self._topic_tokens(weak)):
                    if chapter not in result:
                        result.append(chapter)
        return result

    def _priority_chapters(
        self, course: str, chapters: list[str], days_left: int | None, level: str
    ) -> list[str]:
        if not chapters:
            return []
        if days_left is not None and days_left <= 10:
            return chapters[: min(4, len(chapters))]
        if level == "薄弱":
            return chapters[: min(5, len(chapters))]
        return chapters[: min(3, len(chapters))]

    def _suggested_usage(
        self, goal: str, level: str, days_left: int | None, chapters: list[str]
    ) -> str:
        chapter_text = "、".join(chapters[:3]) if chapters else "前几个核心章节"
        if days_left is not None and days_left <= 7:
            return f"围绕{chapter_text}做薄弱点复盘和限时训练，减少新章节扩张。"
        if level == "薄弱":
            return f"先用{chapter_text}补概念和例题，再进入专题练习。"
        if "考研" in goal:
            return f"用{chapter_text}建立章节框架，再补充综合题和真题变式。"
        return f"按{chapter_text}启动复习，每章形成知识点、例题、复盘三张卡。"

    def _days_left(self, exam_date: Any) -> int | None:
        if not exam_date:
            return None
        try:
            return max((date.fromisoformat(str(exam_date)[:10]) - date.today()).days, 0)
        except (TypeError, ValueError):
            return None

    def _same_course(self, left: str, right: str) -> bool:
        left = left.strip()
        right = right.strip()
        return bool(left and right and (left == right or left in right or right in left))

    def _topic_tokens(self, text: str) -> list[str]:
        raw = str(text)
        tokens = [raw]
        for marker in ["计算", "方法", "应用", "定义", "条件", "理解", "分析", "题"]:
            raw = raw.replace(marker, "")
        tokens.extend(part for part in raw.replace("与", " ").replace("和", " ").split() if part)
        if len(raw) >= 2:
            tokens.extend(raw[index : index + 2] for index in range(len(raw) - 1))
        return [token for token in tokens if token]

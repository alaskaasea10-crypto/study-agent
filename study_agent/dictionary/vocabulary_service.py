from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from study_agent.dictionary.dictionary_client import lookup_word_with_status, normalize_english_word


ERROR_MESSAGES = {
    "invalid_word": "请输入需要查询的英文单词。",
    "not_found": "未查询到该单词，请检查拼写。",
    "timeout": "在线词典响应超时，请稍后重试。",
    "network_error": "在线词典暂时无法连接，请检查网络后重试。",
    "invalid_response": "在线词典返回内容不完整，请稍后重试。",
}


def translate_definitions_if_available(
    definitions: list[dict[str, Any]],
    llm_client: Any | None = None,
) -> dict[str, Any]:
    if not llm_client or not getattr(llm_client, "enabled", False):
        return {
            "translations": [],
            "notice": "当前未配置中文翻译模型，以下展示在线词典英文释义。",
        }
    source_definitions = [str(item.get("definition") or "") for item in definitions[:4] if item.get("definition")]
    if not source_definitions:
        return {"translations": [], "notice": "在线词典没有返回可翻译的英文释义。"}
    result = llm_client.complete_json(
        "你是英汉词典翻译助手。只翻译给定英文定义，不添加新义项。输出 JSON。",
        json.dumps({"definitions": source_definitions, "output": {"translations": ["简洁中文释义"]}}, ensure_ascii=False),
        temperature=0.1,
    )
    if not getattr(result, "used_remote_model", False):
        return {"translations": [], "notice": "中文翻译模型暂时不可用，以下展示在线词典英文释义。"}
    try:
        payload = json.loads(result.content)
        translations = [str(item).strip() for item in payload.get("translations", []) if str(item).strip()]
    except (json.JSONDecodeError, AttributeError, TypeError):
        translations = []
    return {
        "translations": translations[:4],
        "notice": "" if translations else "中文翻译模型暂时不可用，以下展示在线词典英文释义。",
    }


def calculate_next_review(mastery_level: int, feedback: str, now: datetime | None = None) -> dict[str, Any]:
    current = now or datetime.now()
    level = max(1, min(int(mastery_level or 1), 5))
    if feedback == "还不熟":
        level = max(1, level - 1)
    elif feedback == "有点印象":
        level = min(5, level + 1)
    elif feedback in {"已掌握", "已经掌握"}:
        level = min(5, level + 1)
    days = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}[level]
    return {
        "mastery_level": level,
        "next_review_at": (current + timedelta(days=days)).isoformat(timespec="seconds"),
    }


class VocabularyService:
    def __init__(self, llm_client: Any | None = None, lookup_func: Any = lookup_word_with_status) -> None:
        self.llm_client = llm_client
        self.lookup_func = lookup_func

    def parse_query(self, query: str) -> dict[str, Any]:
        text = str(query or "").strip()
        words = [word.lower() for word in re.findall(r"[A-Za-z][A-Za-z'-]{0,39}", text)]
        ignored = {"i", "a", "the", "word", "what", "is", "does", "mean"}
        words = list(dict.fromkeys(word for word in words if word not in ignored and normalize_english_word(word)))
        compact = text.lower().replace(" ", "")
        if any(marker in compact for marker in ["有什么区别", "区别", "difference", "对比"]):
            query_type = "word_comparison"
        elif any(marker in compact for marker in ["怎么记", "如何记", "记不住"]):
            query_type = "memorization_query"
        elif any(marker in compact for marker in ["什么意思", "含义", "meaning"]):
            query_type = "meaning_query"
        elif any(marker in compact for marker in ["怎么用", "用法", "usage", "搭配"]):
            query_type = "usage_query"
        elif any(marker in compact for marker in ["怎么拼", "拼写", "spelling"]):
            query_type = "spelling_query"
        else:
            query_type = "unknown_word"
        return {
            "target_word": words[0] if words else "",
            "secondary_word": words[1] if len(words) > 1 else "",
            "query_type": query_type,
        }

    def lookup(self, word: str) -> dict[str, Any]:
        normalized = normalize_english_word(word)
        if not normalized:
            return {"found": False, "entry": None, "status": "invalid_word", "message": ERROR_MESSAGES["invalid_word"]}
        entry, status = self.lookup_func(normalized)
        translation = translate_definitions_if_available((entry or {}).get("definitions", []), self.llm_client) if entry else {"translations": [], "notice": ""}
        return {
            "found": bool(entry),
            "entry": entry,
            "status": status,
            "message": "" if entry else ERROR_MESSAGES.get(status, "在线词典查询失败，请稍后重试。"),
            "translations": translation["translations"],
            "translation_notice": translation["notice"],
        }

    def analyze(self, query: str) -> dict[str, Any]:
        parsed = self.parse_query(query)
        word = parsed["target_word"]
        if not word:
            return {
                **parsed,
                "found": False,
                "message": "请告诉我具体是哪个英语单词，例如：acknowledge。",
                "status": "missing_word",
                "primary": None,
                "comparison": None,
            }
        primary = self.lookup(word)
        comparison = None
        if parsed["query_type"] == "word_comparison":
            if not parsed["secondary_word"]:
                return {
                    **parsed,
                    "found": False,
                    "message": "请再提供一个需要比较的英文单词。",
                    "status": "missing_secondary_word",
                    "primary": primary,
                    "comparison": None,
                }
            comparison = self.compare_words(word, parsed["secondary_word"])
        return {
            **parsed,
            "found": primary["found"] and (comparison is None or comparison["found"]),
            "message": primary["message"] or (comparison or {}).get("message", ""),
            "status": primary["status"],
            "primary": primary,
            "comparison": comparison,
        }

    def compare_words(self, word_a: str, word_b: str) -> dict[str, Any]:
        first, second = self.lookup(word_a), self.lookup(word_b)
        found = first["found"] and second["found"]
        first_entry = first.get("entry") or {}
        second_entry = second.get("entry") or {}
        first_definition = self._first_definition(first_entry)
        second_definition = self._first_definition(second_entry)
        common_parts = sorted(
            set(first_entry.get("parts_of_speech", []))
            & set(second_entry.get("parts_of_speech", []))
        )
        return {
            "found": found,
            "word_a": first,
            "word_b": second,
            "common_point": (
                f"两词都可作 {', '.join(common_parts)}；具体含义仍需按在线定义和句子语境区分。"
                if found and common_parts
                else "两词的词性或常用义并不完全相同，请结合在线定义判断。" if found else ""
            ),
            "usage_difference": (
                f"{word_a}: {first_definition}；{word_b}: {second_definition}"
                if found else ""
            ),
            "selection_rule": "先确认句中需要的词性，再选择与目标语境最接近的在线定义；如仍不确定，请补充完整句子。" if found else "",
            "message": "" if found else first["message"] or second["message"],
        }

    def build_study_plan(self, entry: dict[str, Any], query_type: str) -> dict[str, Any]:
        word = str(entry.get("word") or "该词")
        tasks = [f"朗读 {word} 和在线例句 2 遍", "记录 1 个核心英文定义", f"使用 {word} 造 1 个句子"]
        if query_type == "memorization_query":
            tasks = [f"按音节朗读 {word} 3 遍", "选择 1 个在线例句做语境记忆", "今晚、明天和 3 天后进行间隔复习"]
        elif query_type == "usage_query":
            tasks = ["对照词性阅读 2 个在线定义", "摘录 1 个在线例句", f"使用 {word} 仿写 2 个句子"]
        return {"tasks": tasks, "estimated_minutes": 8}

    @staticmethod
    def _first_definition(entry: dict[str, Any]) -> str:
        definitions = entry.get("definitions", []) if isinstance(entry.get("definitions"), list) else []
        for item in definitions:
            if isinstance(item, dict) and item.get("definition"):
                return str(item["definition"])
        return "online definition unavailable"

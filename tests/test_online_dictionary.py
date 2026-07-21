from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from study_agent.dictionary.dictionary_client import clear_dictionary_cache, lookup_word_with_status
from study_agent.dictionary.vocabulary_service import VocabularyService, calculate_next_review
from study_agent.memory.storage import JsonMemoryStore
from study_agent.scheduler.proactive_scheduler import ProactiveScheduler


ACKNOWLEDGE_ENTRY = {
    "word": "acknowledge",
    "phonetic": "/əkˈnɒlɪdʒ/",
    "audio_url": "https://example.test/acknowledge.mp3",
    "parts_of_speech": ["verb"],
    "definitions": [
        {
            "part_of_speech": "verb",
            "definition": "To accept or admit the existence or truth of something.",
            "example": "She acknowledged that the decision was difficult.",
            "synonyms": ["admit", "recognize"],
            "antonyms": ["deny"],
        }
    ],
    "synonyms": ["admit", "recognize"],
    "antonyms": ["deny"],
    "source": "DictionaryAPI.dev",
}


def fake_lookup(word: str) -> tuple[dict[str, Any] | None, str]:
    if word in {"acknowledge", "world", "admit"}:
        entry = dict(ACKNOWLEDGE_ENTRY)
        entry["word"] = word
        if word == "admit":
            entry["definitions"] = [{
                "part_of_speech": "verb",
                "definition": "To agree that something is true, especially unwillingly.",
                "example": "He admitted his mistake.",
                "synonyms": ["acknowledge"],
                "antonyms": ["deny"],
            }]
        return entry, "ok"
    return None, "not_found"


def test_query_parser_supports_meaning_memory_usage_and_comparison() -> None:
    service = VocabularyService(lookup_func=fake_lookup)

    assert service.parse_query("world 是什么意思") == {
        "target_word": "world", "secondary_word": "", "query_type": "meaning_query"
    }
    assert service.parse_query("acknowledge 怎么记")["query_type"] == "memorization_query"
    assert service.parse_query("acknowledge 怎么用")["query_type"] == "usage_query"
    assert service.parse_query("acknowledge 和 admit 有什么区别") == {
        "target_word": "acknowledge", "secondary_word": "admit", "query_type": "word_comparison"
    }


def test_acknowledge_returns_online_word_card_without_fabricated_translation() -> None:
    result = VocabularyService(lookup_func=fake_lookup).analyze("我不认识 acknowledge")

    assert result["found"] is True
    assert result["target_word"] == "acknowledge"
    assert result["primary"]["entry"]["parts_of_speech"] == ["verb"]
    assert result["primary"]["entry"]["definitions"][0]["example"]
    assert result["primary"]["entry"]["synonyms"]
    assert result["primary"]["translations"] == []
    assert "英文释义" in result["primary"]["translation_notice"]


def test_comparison_queries_both_words_and_builds_usage_difference() -> None:
    result = VocabularyService(lookup_func=fake_lookup).analyze("acknowledge 和 admit 有什么区别")

    assert result["query_type"] == "word_comparison"
    assert result["comparison"]["found"] is True
    assert "acknowledge:" in result["comparison"]["usage_difference"]
    assert "admit:" in result["comparison"]["usage_difference"]
    assert result["comparison"]["selection_rule"]


def test_missing_word_does_not_make_dictionary_request() -> None:
    calls: list[str] = []

    def tracking_lookup(word: str) -> tuple[None, str]:
        calls.append(word)
        return None, "not_found"

    result = VocabularyService(lookup_func=tracking_lookup).analyze("我不会这个单词")

    assert result["status"] == "missing_word"
    assert calls == []


class FakeResponse:
    status_code = 200

    def json(self) -> list[dict[str, Any]]:
        return [{
            "word": "acknowledge",
            "phonetics": [{"text": "/əkˈnɒlɪdʒ/", "audio": "//example.test/audio.mp3"}],
            "meanings": [{
                "partOfSpeech": "verb",
                "synonyms": ["admit"],
                "definitions": [{
                    "definition": "To accept that something is true.",
                    "example": "He acknowledged the problem.",
                    "synonyms": ["recognize"],
                }],
            }],
        }]


class FakeSession:
    def __init__(self) -> None:
        self.calls = 0

    def get(self, *_: Any, **kwargs: Any) -> FakeResponse:
        self.calls += 1
        assert kwargs["timeout"] == 5.0
        assert "User-Agent" in kwargs["headers"]
        return FakeResponse()


def test_dictionary_client_parses_and_caches_success_for_24_hours() -> None:
    clear_dictionary_cache()
    session = FakeSession()

    first, first_status = lookup_word_with_status("acknowledge", session=session)
    second, second_status = lookup_word_with_status("acknowledge", session=session)

    assert first_status == second_status == "ok"
    assert first == second
    assert first["audio_url"].startswith("https://")
    assert session.calls == 1


def test_timeout_and_not_found_are_friendly() -> None:
    class TimeoutSession:
        @staticmethod
        def get(*_: Any, **__: Any) -> None:
            raise requests.Timeout()

    class NotFoundSession:
        @staticmethod
        def get(*_: Any, **__: Any) -> Any:
            return type("Response", (), {"status_code": 404})()

    clear_dictionary_cache()
    assert lookup_word_with_status("timeoutword", session=TimeoutSession)[1] == "timeout"
    assert lookup_word_with_status("missingword", session=NotFoundSession)[1] == "not_found"


def test_vocabulary_memory_review_intervals_and_due_reminder(tmp_path: Path) -> None:
    memory = JsonMemoryStore(tmp_path / "memory.json")
    saved = memory.add_vocabulary(ACKNOWLEDGE_ENTRY)
    assert saved is not None
    assert saved["mastery_level"] == 1
    assert datetime.fromisoformat(saved["next_review_at"]) > datetime.now()
    assert calculate_next_review(2, "有点印象", datetime(2026, 1, 1))["next_review_at"].startswith("2026-01-08")

    data = memory.load()
    data["vocabulary_memory"][0]["next_review_at"] = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    memory._write(data)
    cards = ProactiveScheduler(memory=memory).generate_cards(simulate=True)
    main_period_messages = " ".join(cards[index]["message"] for index in (0, 2, 4))

    assert "acknowledge" in main_period_messages
    assert "到期生词" in main_period_messages
    assert "到期生词" not in cards[1]["message"]
    assert "到期生词" not in cards[3]["message"]

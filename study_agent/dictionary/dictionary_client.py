from __future__ import annotations

import re
import time
from typing import Any

import requests


API_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
CACHE_TTL_SECONDS = 24 * 60 * 60
_CACHE: dict[str, tuple[float, str, dict[str, Any] | None]] = {}


def normalize_english_word(word: str) -> str | None:
    value = str(word or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z'-]{0,39}", value):
        return None
    return value


def lookup_word(word: str) -> dict[str, Any] | None:
    result, _ = lookup_word_with_status(word)
    return result


def lookup_word_with_status(
    word: str,
    timeout: float = 5.0,
    session: Any = requests,
) -> tuple[dict[str, Any] | None, str]:
    normalized = normalize_english_word(word)
    if not normalized:
        return None, "invalid_word"

    cached = _CACHE.get(normalized)
    if cached and time.time() - cached[0] < CACHE_TTL_SECONDS:
        return cached[2], cached[1]

    try:
        response = session.get(
            API_URL.format(word=normalized),
            timeout=min(max(float(timeout), 0.1), 5.0),
            headers={"User-Agent": "Study-Agent/1.0 (educational dictionary lookup)"},
        )
        if response.status_code == 404:
            _CACHE[normalized] = (time.time(), "not_found", None)
            return None, "not_found"
        if response.status_code != 200:
            return None, "network_error"
        payload = response.json()
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
            return None, "invalid_response"
        result = _parse_entry(payload[0], normalized)
        if not result["definitions"]:
            return None, "invalid_response"
    except requests.Timeout:
        return None, "timeout"
    except (requests.RequestException, ValueError, TypeError, KeyError, OSError):
        return None, "network_error"

    _CACHE[normalized] = (time.time(), "ok", result)
    return result, "ok"


def clear_dictionary_cache() -> None:
    _CACHE.clear()


def _parse_entry(entry: dict[str, Any], word: str) -> dict[str, Any]:
    phonetic = str(entry.get("phonetic") or "")
    audio_url = ""
    phonetics = entry.get("phonetics") if isinstance(entry.get("phonetics"), list) else []
    for item in phonetics:
        if not isinstance(item, dict):
            continue
        phonetic = phonetic or str(item.get("text") or "")
        audio_url = audio_url or str(item.get("audio") or "")
    if audio_url.startswith("//"):
        audio_url = f"https:{audio_url}"

    parts: list[str] = []
    definitions: list[dict[str, Any]] = []
    all_synonyms: list[str] = []
    all_antonyms: list[str] = []
    meanings = entry.get("meanings") if isinstance(entry.get("meanings"), list) else []
    for meaning in meanings:
        if not isinstance(meaning, dict):
            continue
        part = str(meaning.get("partOfSpeech") or "").strip()
        if part and part not in parts:
            parts.append(part)
        all_synonyms.extend(_strings(meaning.get("synonyms")))
        all_antonyms.extend(_strings(meaning.get("antonyms")))
        raw_definitions = meaning.get("definitions") if isinstance(meaning.get("definitions"), list) else []
        for definition in raw_definitions:
            if not isinstance(definition, dict):
                continue
            text = str(definition.get("definition") or "").strip()
            if not text:
                continue
            synonyms = _unique(_strings(definition.get("synonyms")))
            antonyms = _unique(_strings(definition.get("antonyms")))
            definitions.append({
                "part_of_speech": part,
                "definition": text,
                "example": str(definition.get("example") or "").strip(),
                "synonyms": synonyms[:8],
                "antonyms": antonyms[:8],
            })
            all_synonyms.extend(synonyms)
            all_antonyms.extend(antonyms)

    return {
        "word": word,
        "phonetic": phonetic,
        "audio_url": audio_url,
        "parts_of_speech": parts[:5],
        "definitions": definitions[:8],
        "synonyms": _unique(all_synonyms)[:16],
        "antonyms": _unique(all_antonyms)[:16],
        "source": "DictionaryAPI.dev",
    }


def _strings(value: Any) -> list[str]:
    return [str(item).strip() for item in value if str(item).strip()] if isinstance(value, list) else []


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))

from __future__ import annotations

from typing import Any

import requests


OPEN_LIBRARY_SEARCH_URL = "https://openlibrary.org/search.json"


def search_open_library_books(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Search public Open Library metadata without downloading book content."""
    query = query.strip()
    if not query:
        return []

    safe_limit = max(1, min(int(limit), 12))
    try:
        response = requests.get(
            OPEN_LIBRARY_SEARCH_URL,
            params={"q": query, "limit": safe_limit},
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError, TypeError):
        return []

    books: list[dict[str, Any]] = []
    for doc in payload.get("docs", [])[:safe_limit]:
        title = str(doc.get("title") or "").strip()
        if not title:
            continue

        isbn_values = doc.get("isbn") or []
        isbn = str(isbn_values[0]) if isinstance(isbn_values, list) and isbn_values else ""
        cover_id = doc.get("cover_i")
        languages = doc.get("language") or []
        subjects = doc.get("subject") or []
        key = str(doc.get("key") or "").strip()

        books.append(
            {
                "title": title,
                "author": ", ".join(doc.get("author_name") or []) or "未知作者",
                "first_publish_year": doc.get("first_publish_year") or "未知",
                "isbn": isbn,
                "subject": subjects[:6] if isinstance(subjects, list) else [],
                "language": languages[:4] if isinstance(languages, list) else [],
                "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else "",
                "open_library_key": key,
                "source": "Open Library",
                "public_url": f"https://openlibrary.org{key}" if key else "https://openlibrary.org",
            }
        )
    return books

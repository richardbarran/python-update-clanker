# /// script
# requires-python = ">=3.10,<3.12"
# dependencies = ["changelogs==0.15.0"]
# ///
"""Retrieve linked documents in the review helper's isolated Python 3.10 or 3.11 process."""

from __future__ import annotations

import contextlib
import importlib
import json
import sys
from typing import Any, Callable


def fetch_documents(
    session: Any, urls: list[str], get_content: Callable[..., str | None]
) -> list[dict[str, str | None]]:
    """Ask changelogs for one document at a time, retaining the final response URL."""
    documents = []
    for url in urls:
        final_url = None

        def record(response: Any, **kwargs: Any) -> None:
            nonlocal final_url
            if response.status_code == 200 and 'json' not in response.headers.get('Content-Type', '').lower():
                final_url = response.url

        session.hooks['response'].append(record)
        try:
            content = get_content(session=session, urls=[url])
        finally:
            session.hooks['response'].remove(record)
        if content:
            documents.append({'content': content, 'url': final_url})
    return documents


def lookup(name: str) -> dict[str, Any]:
    """Retrieve the linked changelog documents for a distribution."""
    from changelogs import changelogs  # type: ignore[import-untyped]

    def documents(session: Any, urls: list[str]) -> list[dict[str, str | None]]:
        return fetch_documents(session, urls, changelogs.get_content)

    def raw_content(content: list[dict[str, str | None]], **kwargs: Any) -> dict[str, list[dict[str, str | None]]]:
        return {'documents': content} if content else {}

    result: dict[str, Any] = changelogs.get(name, functions={'get_content': documents, 'parse': raw_content})
    return result


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-import']:
        importlib.import_module('changelogs.changelogs')

        sys.exit(0)
    with contextlib.redirect_stdout(sys.stderr):
        result = lookup(sys.argv[1])
    print(json.dumps(result))

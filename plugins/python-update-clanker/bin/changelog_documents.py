"""Retrieve linked documents in the review helper's isolated Python 3.10 process."""

import contextlib
import json
import sys


def fetch_documents(session, urls, get_content):
    """Ask changelogs for one document at a time, retaining the final response URL."""
    documents = []
    for url in urls:
        final_url = None

        def record(response, **kwargs):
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


def lookup(name):
    from changelogs import changelogs

    def documents(session, urls):
        return fetch_documents(session, urls, changelogs.get_content)

    def raw_content(content, **kwargs):
        return {'documents': content} if content else {}

    return changelogs.get(name, functions={'get_content': documents, 'parse': raw_content})


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = lookup(sys.argv[1])
    print(json.dumps(result))

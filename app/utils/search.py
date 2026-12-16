SEARCH_TEXT_LIMIT = 80


def clean_search_text(text):
    """What was typed in a search box, trimmed and kept short."""
    return (text or "").strip()[:SEARCH_TEXT_LIMIT]

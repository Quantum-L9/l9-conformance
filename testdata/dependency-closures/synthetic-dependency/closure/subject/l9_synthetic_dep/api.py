"""Synthetic test subject: one pure function over one mapping argument."""


def summarize(request):
    text = request.get("text")
    if not isinstance(text, str):
        return {"outcome": "rejected", "reason": "text_missing"}
    words = text.split()
    return {"outcome": "ok", "words": len(words), "normalized": " ".join(words).lower()}

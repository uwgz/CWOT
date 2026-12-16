"""The daily and weekly report forms every business starts with (changeable or switched off by an administrator)."""

RATING = ["Very good", "Good", "Normal", "Slow", "Very slow"]
SATISFACTION = ["Very satisfied", "Satisfied", "Neutral", "Unsatisfied", "Very unsatisfied"]

DAILY = {
    "title": "Daily report",
    "frequency": "daily",
    "days": [0, 1, 2, 3, 4, 5],                       # Monday to Saturday
    "questions": [
        {"id": "d1", "kind": "choice", "label": "How was business today?", "required": True, "options": RATING},
        {"id": "d2", "kind": "long", "label": "What went well today?", "required": False},
        {"id": "d3", "kind": "long", "label": "What problems or challenges did you face?", "required": False},
        {"id": "d4", "kind": "choice", "label": "How satisfied were customers today?", "required": False, "options": SATISFACTION},
        {"id": "d5", "kind": "long", "label": "What did customers complain about, or ask for that we don't have?", "required": False},
        {"id": "d6", "kind": "long", "label": "Anything unusual about customers today (behaviour, requests, payments)?", "required": False},
        {"id": "d7", "kind": "long", "label": "What could we do better tomorrow?", "required": False},
    ],
}

WEEKLY = {
    "title": "Weekly report",
    "frequency": "weekly",
    "days": [5],                                      # due on Saturday
    "questions": [
        {"id": "w1", "kind": "choice", "label": "How did this week go overall?", "required": True, "options": RATING},
        {"id": "w2", "kind": "long", "label": "Main results this week", "required": False},
        {"id": "w3", "kind": "long", "label": "Biggest challenges this week, and what caused them", "required": False},
        {"id": "w4", "kind": "choice", "label": "Customer satisfaction this week", "required": False, "options": SATISFACTION},
        {"id": "w5", "kind": "long", "label": "What customers liked most", "required": False},
        {"id": "w6", "kind": "long", "label": "What customers complained about", "required": False},
        {"id": "w7", "kind": "long", "label": "Unusual things you noticed (customers, competitors, prices, stock)", "required": False},
        {"id": "w8", "kind": "long", "label": "Products or services customers asked for that we don't offer", "required": False},
        {"id": "w9", "kind": "long", "label": "What should we improve next week?", "required": False},
        {"id": "w10", "kind": "long", "label": "Do you need any help from management?", "required": False},
    ],
}

DEFAULT_FORMS = [DAILY, WEEKLY]

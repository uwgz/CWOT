"""Surveys: checking questions and answers, and adding answers up.

    {"id": "q7k2", "kind": "list", "label": "Products you saw", "required": true,
     "columns": [{"id": "c1", "label": "Product", "kind": "text"},
                 {"id": "c2", "label": "Unit", "kind": "unit", "units": ["kg", "l", "dozen", …]},
                 {"id": "c3", "label": "Price", "kind": "number"}]}
    {"id": "q9", "kind": "choice", "label": "Where?", "required": false, "options": ["Kigali", "Huye"]}

Answers by question id: text "…", number 1200.0, choice "Kigali", choices [..], list [["Cement", "bag", 11500.0]]."""
import re
from datetime import timezone
from io import BytesIO

from app.extensions import db
from app.models import Survey, SurveyResponse
from app.models.business.survey import COLUMN_KINDS, DEFAULT_UNITS, QUESTION_KINDS, new_token, unit_key

MAX_QUESTIONS = 40
MAX_OPTIONS = 30
MAX_COLUMNS = 6
MAX_ROWS = 500                 # rows in one list answer (people can send the survey again for more)
MAX_RESPONSES = 20_000         # per survey: a link anyone can open must not fill the database
LABEL_MAX = 200
OPTION_MAX = 100
TEXT_MAX = {"text": 300, "long": 3000}
CELL_MAX = 200
ID_RE = re.compile(r"^[a-z0-9]{1,12}$")


class SurveyError(Exception):
    pass


# ------------------------------------------------------------------ questions

def clean_questions(raw):
    """The builder's questions (a list of dicts) checked and trimmed. Raises SurveyError with what to fix."""
    if not isinstance(raw, list) or not raw:
        raise SurveyError("Add at least one question.")
    if len(raw) > MAX_QUESTIONS:
        raise SurveyError(f"A survey can have at most {MAX_QUESTIONS} questions.")
    out, ids = [], set()
    for n, q in enumerate(raw, 1):
        if not isinstance(q, dict):
            raise SurveyError("Something went wrong with the questions. Reload the page and try again.")
        kind = q.get("kind")
        label = str(q.get("label") or "").strip()[:LABEL_MAX]
        if kind not in QUESTION_KINDS:
            raise SurveyError(f"Question {n}: choose what kind of answer it takes.")
        if not label:
            raise SurveyError(f"Question {n}: write the question.")
        qid = str(q.get("id") or "").lower()
        if not ID_RE.match(qid) or qid in ids:
            qid = _free_id("q", ids)
        ids.add(qid)
        item = {"id": qid, "kind": kind, "label": label, "required": bool(q.get("required"))}
        if kind in ("choice", "choices"):
            options, seen = [], set()
            for o in q.get("options") or []:
                o = str(o).strip()[:OPTION_MAX]
                if o and o.lower() not in seen:
                    seen.add(o.lower())
                    options.append(o)
            if len(options) < 2:
                raise SurveyError(f"Question {n}: give at least two choices, one per line.")
            if len(options) > MAX_OPTIONS:
                raise SurveyError(f"Question {n}: at most {MAX_OPTIONS} choices.")
            item["options"] = options
        if kind == "list":
            columns, cids = [], set()
            for c in q.get("columns") or []:
                if not isinstance(c, dict):
                    continue
                clabel = str(c.get("label") or "").strip()[:60]
                if not clabel:
                    continue
                cid = str(c.get("id") or "").lower()
                if not ID_RE.match(cid) or cid in cids:
                    cid = _free_id("c", cids)
                cids.add(cid)
                ckind = c.get("kind") if c.get("kind") in COLUMN_KINDS else "text"
                column = {"id": cid, "label": clabel, "kind": ckind}
                if ckind == "unit":                    # the suggestions shown on the phone
                    units, seen = [], set()
                    for u in (c.get("units") or DEFAULT_UNITS)[:30]:
                        u = " ".join(str(u).split())[:30]
                        if u and u.lower() not in seen:
                            seen.add(u.lower())
                            units.append(u)
                    column["units"] = units or list(DEFAULT_UNITS)
                columns.append(column)
            if not columns:
                raise SurveyError(f"Question {n}: name at least one box for each row, e.g. Product and Price.")
            if len(columns) > MAX_COLUMNS:
                raise SurveyError(f"Question {n}: at most {MAX_COLUMNS} boxes per row.")
            item["columns"] = columns
        out.append(item)
    return out


def _free_id(prefix, taken):
    n = 1
    while f"{prefix}{n}" in taken:
        n += 1
    return f"{prefix}{n}"


def _unique_token():
    for _ in range(20):
        token = new_token()
        if not Survey.query.filter_by(token=token).first():
            return token
    raise SurveyError("Could not make a link. Try again.")


# A survey is made in steps (pop-ups on the Surveys page): 1 the title and the message (the survey is then a draft:
# its link takes no answers), 2 the questions, 3 open it and share the link.
STEPS = (("details", "Title and message"), ("questions", "Questions"), ("share", "Open and share"))


def steps(survey):
    """[{key, n, label, done}]: a draft's steps (all done once it is open)."""
    done = {"details": True, "questions": bool(survey.questions), "share": not survey.draft}
    return [{"key": k, "n": n, "label": label, "done": done[k]} for n, (k, label) in enumerate(STEPS, 1)]


def next_step(survey):
    return next((s for s in steps(survey) if not s["done"]), None)


def _details(title, intro):
    title = " ".join((title or "").split())[:120]
    if not title:
        raise SurveyError("Give the survey a title.")
    if not (intro or "").strip():
        raise SurveyError("Write a message to the people answering: what the survey is for and how to answer.")
    return title, (intro or "").strip()[:600]


def start(user, title, intro):
    """Step 1: a draft survey (closed, no questions yet)."""
    title, intro = _details(title, intro)
    survey = Survey(business_id=user.business_id, title=title, intro=intro, questions=[], token=_unique_token(),
                    created_by_name=user.full_name, is_open=False, draft=True)
    db.session.add(survey)
    return survey


def save_details(survey, title, intro):
    survey.title, survey.intro = _details(title, intro)


def save_questions(survey, questions):
    survey.questions = clean_questions(questions)     # a new list, so the JSON column is saved


def publish(survey):
    """Step 3: the link takes answers."""
    if not survey.questions:
        raise SurveyError("Add the questions first (step 2).")
    survey.draft, survey.is_open = False, True


def new_link(survey):
    """A new address: the old link stops working (e.g. it was shared with the wrong people)."""
    survey.token = _unique_token()


# ------------------------------------------------------------------ answers

def parse_number(text):
    """'1,250' / '1 250' / '1250.5' -> float; None when empty. Raises ValueError when not a number."""
    text = (text or "").strip().replace(" ", "").replace(" ", "").replace(",", "")
    if not text:
        return None
    value = float(text)
    if value != value or abs(value) > 1e15:          # NaN, or absurdly large
        raise ValueError
    return value


def clean_answers(survey, form):
    """(answers, errors) from the public form. errors = {question id: message}."""
    answers, errors = {}, {}
    for q in survey.questions or []:
        qid, kind = q["id"], q["kind"]
        name = f"q_{qid}"
        if kind in ("text", "long"):
            value = (form.get(name) or "").strip()[:TEXT_MAX[kind]]
            if value:
                answers[qid] = value
        elif kind == "number":
            try:
                value = parse_number(form.get(name))
            except ValueError:
                errors[qid] = "Write a number, e.g. 1500."
                continue
            if value is not None:
                answers[qid] = value
        elif kind == "choice":
            value = form.get(name) or ""
            if value in q["options"]:
                answers[qid] = value
        elif kind == "choices":
            picked = set(form.getlist(name))
            value = [o for o in q["options"] if o in picked]
            if value:
                answers[qid] = value
        elif kind == "list":
            rows, problem = _list_rows(q, form)
            if problem:
                errors[qid] = problem
                continue
            if rows:
                answers[qid] = rows
        if q.get("required") and qid not in answers and qid not in errors:
            errors[qid] = "Add at least one row." if kind == "list" else "Please answer this question."
    return answers, errors


def _list_rows(q, form):
    cols = q["columns"]
    cells = [form.getlist(f"l_{q['id']}_{c['id']}") for c in cols]
    count = max((len(c) for c in cells), default=0)
    rows = []
    for i in range(count):
        raw = [(cells[j][i] if i < len(cells[j]) else "").strip()[:CELL_MAX] for j in range(len(cols))]
        if not any(raw):
            continue                                  # an empty row: left as it was
        row = []
        for col, text in zip(cols, raw):
            if col["kind"] == "number":
                try:
                    row.append(parse_number(text))
                except ValueError:
                    return [], f"Row {len(rows) + 1}: {col['label']} must be a number, e.g. 1500."
            else:
                row.append(text or None)
        rows.append(row)
        if len(rows) > MAX_ROWS:
            return [], f"At most {MAX_ROWS} rows at a time. Send these, then open the link again for more."
    return rows, None


def save_response(survey, answers):
    if SurveyResponse.query.filter_by(survey_id=survey.id).count() >= MAX_RESPONSES:
        raise SurveyError("This survey is full and takes no more answers.")
    response = SurveyResponse(business_id=survey.business_id, survey_id=survey.id, answers=answers)
    db.session.add(response)
    return response


# ------------------------------------------------------------------ adding up

def num(value):
    """1250 -> '1,250'; 12.5 -> '12.5'; None -> ''."""
    if value is None:
        return ""
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def summary(survey, responses):
    """One entry per question: what the answers add up to (for the results page)."""
    out = []
    for q in survey.questions or []:
        values = [r.answers.get(q["id"]) for r in responses if r.answers.get(q["id"]) not in (None, "", [])]
        item = {"q": q, "answered": len(values)}
        if q["kind"] in ("text", "long"):
            item["latest"] = [(r.created_at, r.answers[q["id"]]) for r in reversed(responses)
                              if r.answers.get(q["id"])][:30]
        elif q["kind"] == "number":
            item["stats"] = _stats([v for v in values if isinstance(v, (int, float))])
        elif q["kind"] in ("choice", "choices"):
            counts = {o: 0 for o in q["options"]}
            for v in values:
                for o in (v if isinstance(v, list) else [v]):
                    if o in counts:
                        counts[o] += 1
            top = max(counts.values(), default=0) or 1
            item["options"] = [{"label": o, "count": c, "pct": round(100 * c / len(values)) if values else 0,
                                "bar": round(100 * c / top)} for o, c in counts.items()]
        elif q["kind"] == "list":
            item.update(list_summary(q, values))
        out.append(item)
    return out


def _stats(numbers):
    if not numbers:
        return None
    return {"count": len(numbers), "min": min(numbers), "max": max(numbers), "avg": sum(numbers) / len(numbers),
            "sum": sum(numbers)}


def list_summary(q, answers):
    """A list question's rows grouped by the first text box (and the unit): how often named, and the lowest,
    average and highest of each number."""
    cols = q["columns"]
    key_at = next((i for i, c in enumerate(cols) if c["kind"] == "text"), None)
    unit_at = next((i for i, c in enumerate(cols) if c["kind"] == "unit"), None)
    number_cols = [(i, c) for i, c in enumerate(cols) if c["kind"] == "number"]
    rows = [row for answer in answers if isinstance(answer, list) for row in answer if isinstance(row, list)]
    groups = {}
    if key_at is not None:
        for row in rows:
            name = row[key_at] if key_at < len(row) else None
            if not name:
                continue
            unit = (row[unit_at] if unit_at is not None and unit_at < len(row) else None) or ""
            key = (" ".join(str(name).lower().split()), unit_key(unit))
            g = groups.setdefault(key, {"name": str(name).strip(), "unit": unit_key(unit), "count": 0,
                                        "numbers": [[] for _ in number_cols]})
            g["count"] += 1
            for k, (i, _) in enumerate(number_cols):
                v = row[i] if i < len(row) else None
                if isinstance(v, (int, float)):
                    g["numbers"][k].append(v)
    grouped = sorted(groups.values(), key=lambda g: (-g["count"], g["name"].lower(), g["unit"]))
    for g in grouped:
        g["stats"] = [_stats(values) for values in g.pop("numbers")]
    return {"rows": len(rows), "key_label": cols[key_at]["label"] if key_at is not None else None,
            "unit_label": cols[unit_at]["label"] if unit_at is not None else None,
            "number_cols": [c for _, c in number_cols], "groups": grouped}


# ------------------------------------------------------------------ Excel

def _local(value):
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(tzinfo=None)     # as stored, like the rest of the app


def excel(survey, responses, business_name=""):
    """The answers as an .xlsx: one sheet with a row per response, one sheet per list question with a row per
    list row, and one with each list question's summary."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    bold, head_fill = Font(bold=True), PatternFill("solid", fgColor="E8F1FB")
    wb = Workbook()
    names = set()

    def sheet(title, first=False):
        base = re.sub(r"[\\/*?:\[\]]", " ", title).strip()[:28] or "Sheet"
        name, n = base, 2
        while name.lower() in names:
            name, n = f"{base[:25]} {n}", n + 1
        names.add(name.lower())
        if first:
            wb.active.title = name
            return wb.active
        return wb.create_sheet(name)

    def header(ws, cells):
        ws.append(cells)
        for c in ws[ws.max_row]:
            c.font, c.fill = bold, head_fill
        ws.freeze_panes = f"A{ws.max_row + 1}"     # (a string: asking for the cell itself would add an empty row)

    def widths(ws):
        for i, col in enumerate(ws.columns, 1):
            longest = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 2), 60)

    simple = [q for q in survey.questions or [] if q["kind"] != "list"]
    lists = [q for q in survey.questions or [] if q["kind"] == "list"]

    ws = sheet("Answers", first=True)
    header(ws, ["No.", "Date"] + [q["label"] for q in simple] + [f"{q['label']} (rows)" for q in lists])
    for n, r in enumerate(responses, 1):
        row = [n, _local(r.created_at)]
        for q in simple:
            v = r.answers.get(q["id"])
            row.append(", ".join(v) if isinstance(v, list) else v)
        row += [len(r.answers.get(q["id"]) or []) for q in lists]
        ws.append(row)
    for cell in ws["B"][1:]:
        cell.number_format = "yyyy-mm-dd hh:mm"
    widths(ws)

    for q in lists:
        ws = sheet(q["label"])
        header(ws, ["No.", "Date"] + [c["label"] for c in q["columns"]])
        for n, r in enumerate(responses, 1):
            for row in r.answers.get(q["id"]) or []:
                ws.append([n, _local(r.created_at)] + list(row))
        for cell in ws["B"][1:]:
            cell.number_format = "yyyy-mm-dd hh:mm"
        widths(ws)

        s = list_summary(q, [r.answers.get(q["id"]) for r in responses if r.answers.get(q["id"])])
        if s["key_label"]:
            ws = sheet(f"{q['label']} summary")
            cells = [s["key_label"]] + ([s["unit_label"]] if s["unit_label"] else []) + ["Times named"]
            for c in s["number_cols"]:
                cells += [f"{c['label']} lowest", f"{c['label']} average", f"{c['label']} highest"]
            header(ws, cells)
            for g in s["groups"]:
                line = [g["name"]] + ([g["unit"]] if s["unit_label"] else []) + [g["count"]]
                for st in g["stats"]:
                    line += [st["min"], round(st["avg"], 2), st["max"]] if st else ["", "", ""]
                ws.append(line)
            widths(ws)

    wb.properties.title = survey.title
    wb.properties.creator = business_name or "CountWellOne"
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf

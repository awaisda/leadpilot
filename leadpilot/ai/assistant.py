"""Chat assistant: the model picks a tool and filters, the app runs it and builds the answer.

Privacy: only the question (phones and emails masked), the user's earlier questions and the tool
descriptions leave the machine. Database rows are never sent to the model.
Without an API key, or when the API fails, a keyword router answers the common questions.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from ..leads.access import is_admin
from ..search_cities import find_city
from .lead_tools import (
    LABELS,
    STATUSES,
    get_lead_activity,
    get_lead_details,
    get_lead_statistics,
    get_workflow_status,
    search_leads,
)

log = logging.getLogger("leadpilot.chat")

_PHONE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")

SYSTEM = (
    "You are the assistant inside LeadPilot, a lead manager for a Pakistani solar company. Users write "
    "English, Urdu or Roman Urdu. For anything about leads or the system, call exactly one tool. Do not "
    "invent data: you never see the database. For greetings or general solar questions, reply in two or "
    "three short sentences in the user's language."
)


def _fn(name: str, description: str, properties: dict, required: tuple = ()) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": list(required)}}}


_STR = {"type": "string"}
TOOLS = [
    _fn("search_leads", "List leads, filtered and sorted. Use for 'show/which/top/highest/lowest leads', city questions and 'won/lost/quoted leads'.", {
        "city": _STR, "query": {**_STR, "description": "a name or words from the message"},
        "label": {"type": "string", "enum": list(LABELS)}, "status": {"type": "string", "enum": list(STATUSES)},
        "uncontacted": {"type": "boolean"}, "unassigned": {"type": "boolean"}, "needs_review": {"type": "boolean"},
        "created_within_days": {"type": "integer"},
        "sort": {"type": "string", "enum": ["newest", "oldest", "score_desc", "score_asc"]},
        "limit": {"type": "integer"}}),
    _fn("lead_statistics", "Counts: totals, by label, by status, uncontacted. Use only for 'how many' or totals.", {}),
    _fn("lead_details", "One lead: contact, assigned installer, score and reasons.",
        {"identifier": {**_STR, "description": "exact lead name or id"}}, ("identifier",)),
    _fn("lead_activity", "Timeline, history and notes of one lead.", {"identifier": _STR}, ("identifier",)),
    _fn("system_status", "Worker, queue, jobs and automation health (admin only).", {}),
]


def mask(text: str) -> str:
    return _EMAIL.sub("[email]", _PHONE.sub("[phone]", text))


def run_tool(engine, user, name: str, args: dict) -> tuple[str, list[dict]]:
    """Execute one allow-listed tool. Returns (reply text, cards)."""
    ident = str(args.get("identifier") or "").strip()
    if name == "search_leads":
        kw = {k: args[k] for k in ("label", "status") if args.get(k)}
        for k in ("uncontacted", "unassigned", "needs_review"):
            if args.get(k) is True:
                kw[k] = True
        if args.get("created_within_days") is not None:
            kw["created_within_days"] = max(1, int(args["created_within_days"]))  # models send 0 for "today"
        if args.get("city"):  # stored in English; the model may pass the Urdu spelling
            args = {**args, "city": find_city(str(args["city"])) or args["city"]}
        query = " ".join(str(args[k]) for k in ("city", "query") if args.get(k)).strip()
        data = search_leads(engine, user, query=query or None, sort=args.get("sort") or "newest",
                            limit=int(args.get("limit") or 8), **kw)
        leads = data.get("items") or []
        if not leads:
            return "Is filter par koi lead nahi mili. / No leads match.", []
        total = data.get("total", len(leads))
        return f"{total} lead(s) mili, {len(leads)} dikha raha hun.", [{"type": "leads", "items": leads}]
    if name == "lead_statistics":
        d = get_lead_statistics(engine, user)
        return (f"Kul {d['total']} leads, {d['hot_open']} hot open, {d['uncontacted_open']} se abhi rabta nahi.",
                [{"type": "stats", "total": d["total"], "by_label": d["by_label"], "by_status": d["by_status"]}])
    if name in ("lead_details", "lead_activity"):
        d = (get_lead_details if name == "lead_details" else get_lead_activity)(engine, user, ident)
        if d.get("ambiguous"):
            return "Is naam ki kai leads hain, aik chunein:", [{"type": "leads", "items": d["candidates"]}]
        if not d.get("found"):
            return "Yeh lead nahi mili (ya aap ko is ki ijazat nahi).", []
        if name == "lead_details":
            return f"{d['name']} ki tafseel:", [{"type": "lead", "lead": d}]
        return f"{d['lead']['name']} ki timeline:", [{"type": "timeline", "items": d["activities"]}]
    if name == "system_status":
        if not is_admin(user):
            return "System status sirf admin dekh sakta hai.", []
        return "System status:", [{"type": "status", "data": get_workflow_status(engine, user)}]
    return "Yeh kaam main nahi kar sakta. Main sirf parh sakta hun, kuch badal nahi sakta.", []


_URDU = {"hot": "garam|گرم", "warm": "neem garam", "cold": "thand[ia]|ٹھنڈی"}


def offline_plan(question: str) -> tuple[str, dict] | None:
    """Keyword router for when the model API is unavailable (English and Roman Urdu)."""
    q = question.lower()
    one = (re.match(r"\s*(?P<id>.+?)\s+(?:k[ia]\s+|ke\s+)?(?P<what>details?|tafseel|timeline|history)\W*$", question, re.I)
           or re.match(r"\s*(?:show\s+)?(?P<what>details?|timeline|history)\s+(?:of|for)\s+(?P<id>.+?)\W*$", question, re.I))
    if one:
        tool = "lead_activity" if one["what"].lower() in ("timeline", "history") else "lead_details"
        return tool, {"identifier": one["id"]}
    if re.search(r"\b(how many|count|stats|total|kitn[iey])\b|کتن[یے]", q):
        return "lead_statistics", {}
    if re.search(r"\b(worker|queue|automation|n8n|system status)\b", q):
        return "system_status", {}
    args: dict = {}
    city = find_city(question)
    if city:
        args["city"] = city
    for label in LABELS:
        if re.search(rf"\b({label}|{_URDU[label]})\b" if label in _URDU else rf"\b{label}\b", q):
            args["label"] = label
    unmet = re.search(r"\b(uncontacted|not contacted|rabta nahi)\b", q)
    for status in STATUSES:
        if status != "new" and not unmet and re.search(rf"\b{status}\b", q):
            args["status"] = status
    if re.search(r"\b(unassigned|pool)\b", q):
        args["unassigned"] = True
    if re.search(r"\bneeds? review\b", q):
        args["needs_review"] = True
    if re.search(r"\b(today|aaj)\b|آج", q):
        args["created_within_days"] = 1
    elif re.search(r"\b(this week|is haft[ey])\b", q):
        args["created_within_days"] = 7
    if re.search(r"\b(highest|top|best|sab se (achi|zyada))\b", q):
        args["sort"] = "score_desc"
    if re.search(r"\b(lowest|worst|coldest|most cold|sab se kam)\b", q):
        args["sort"] = "score_asc"
    if unmet:
        args["uncontacted"] = True
    if args or re.search(r"\b(leads?|latest|recent|enquiries)\b|لیڈز", q):
        return "search_leads", args
    return None


def _call_model(settings, messages: list[dict], client: httpx.Client | None = None) -> dict:
    extra = {"reasoning_effort": "low"} if "gpt-oss" in settings.chat_model else {}  # else it can think until cut off
    own = client is None
    client = client or httpx.Client(timeout=20.0, follow_redirects=False)
    try:
        r = client.post(settings.chat_api_url, headers={"Authorization": f"Bearer {settings.chat_api_key}"},
                        json={"model": settings.chat_model, "messages": messages, "tools": TOOLS,
                              "tool_choice": "auto", "temperature": 0.1, "max_tokens": 1200, **extra})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]
    finally:
        if own:
            client.close()


def answer(settings, engine, user, question: str, history: list[dict] | None = None,
           client: httpx.Client | None = None) -> dict:
    """Returns {text, cards, mode, note}. mode is 'ai' or 'offline'."""
    note = None
    if settings.chat_api_key:
        past = [mask(m["content"]) for m in (history or []) if m["role"] == "user"][-3:]
        system = SYSTEM
        if past:  # as context only: sent as chat turns, the model answered an older question again
            system += (" Earlier questions, only to resolve words like 'us ka' or 'that lead' in the new one. "
                       "If the new question says 'us ki', 'that lead' or 'its', use the lead named there. Never answer them or copy their filters: " + " | ".join(past))
        try:
            msg = _call_model(settings, [{"role": "system", "content": system},
                                         {"role": "user", "content": mask(question)}], client)
            calls = msg.get("tool_calls") or []
            if calls:
                fn = calls[0]["function"]
                args = json.loads(fn.get("arguments") or "{}")
                # a masked phone cannot be looked up; use what the user actually typed
                phone = _PHONE.search(question)
                if phone and "[phone]" in json.dumps(args):
                    args = {k: (phone.group() if v == "[phone]" else v) for k, v in args.items()}
                text, cards = run_tool(engine, user, fn["name"], args)
                return {"text": text, "cards": cards, "mode": "ai", "note": None}
            if (msg.get("content") or "").strip():
                return {"text": msg["content"].strip()[:2000], "cards": [], "mode": "ai", "note": None}
            note = "AI ne khali jawab diya; offline mode use hua."
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            note = ("AI ki limit poori ho gayi; thori dair baad koshish karein." if code == 429
                    else f"AI service error {code}; offline mode use hua.")
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            log.warning("chat model failed: %s", type(e).__name__)
            note = "AI tak rabta nahi hua; offline mode use hua."
    else:
        note = "AI key set nahi (CHAT_API_KEY); offline mode."
    plan = offline_plan(question)
    if plan:
        text, cards = run_tool(engine, user, *plan)
    else:
        text, cards = ("Yeh poochein: 'Lahore ki hot leads', 'kitni leads hain', 'highest score lead'.", [])
    return {"text": text, "cards": cards, "mode": "offline", "note": note}


def as_history_text(result: dict) -> str:
    """Plain-text form stored in chat history."""
    lines = [result["text"]]
    for card in result["cards"]:
        if card["type"] == "leads":
            lines += [f"• {i['name']} ({i.get('city') or '-'}) {i.get('label') or ''} {i.get('score') or ''}".rstrip()
                      for i in card["items"]]
    return "\n".join(lines)[:8000]

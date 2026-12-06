"""Offline router score on 63 questions. Run: python -m tests.chat_eval

Live model (needs CHAT_API_KEY in .env): python -m tests.chat_eval --live
Each case: (question, expected tool or None, expected filters).
"""
import json
import sys
import time

import httpx

from leadpilot.ai.assistant import SYSTEM, _call_model, offline_plan
from leadpilot.config import Settings

S, T, D, A, Y = "search_leads", "lead_statistics", "lead_details", "lead_activity", "system_status"
CASES = [
    ("how many leads do we have", T, {}), ("total leads?", T, {}), ("lead count", T, {}), ("show stats", T, {}),
    ("kitni leads hain", T, {}), ("kitne leads aaye", T, {}), ("کتنی leads ہیں", T, {}), ("کل کتنی لیڈز ہیں", T, {}),
    ("is the worker running", Y, {}), ("queue ka kya haal hai", Y, {}), ("n8n status", Y, {}), ("automation chal rahi hai?", Y, {}),
    ("show leads", S, {}), ("latest leads", S, {}), ("recent enquiries", S, {}), ("nayi leads dikhao", S, {}),
    ("hot leads", S, {"label": "hot"}), ("hot leads dikhao", S, {"label": "hot"}), ("warm leads", S, {"label": "warm"}),
    ("cold leads list", S, {"label": "cold"}), ("garam leads dikhao", S, {"label": "hot"}),
    ("گرم لیڈز دکھاؤ", S, {"label": "hot"}), ("thandi leads", S, {"label": "cold"}),
    ("Lahore ki leads", S, {"city": "Lahore"}), ("leads from Karachi", S, {"city": "Karachi"}),
    ("Multan wali leads", S, {"city": "Multan"}), ("لاہور کی leads", S, {"city": "Lahore"}),
    ("کراچی کی لیڈز", S, {"city": "Karachi"}), ("Faisalabad hot leads", S, {"city": "Faisalabad", "label": "hot"}),
    ("Lahore ki hot leads", S, {"city": "Lahore", "label": "hot"}), ("Rawalpindi warm", S, {"city": "Rawalpindi", "label": "warm"}),
    ("highest score lead", S, {"sort": "score_desc"}), ("top leads", S, {"sort": "score_desc"}),
    ("best lead kon si hai", S, {"sort": "score_desc"}), ("sab se achi lead", S, {"sort": "score_desc"}),
    ("sab se zyada score wali", S, {"sort": "score_desc"}), ("lowest score", S, {"sort": "score_asc"}),
    ("worst lead", S, {"sort": "score_asc"}), ("sab se kam score", S, {"sort": "score_asc"}),
    ("uncontacted leads", S, {"uncontacted": True}), ("not contacted yet", S, {"uncontacted": True}),
    ("jin se rabta nahi hua", S, {"uncontacted": True}), ("rabta nahi kiya", S, {"uncontacted": True}),
    ("unassigned leads", S, {"unassigned": True}), ("pool wali leads", S, {"unassigned": True}),
    ("won leads", S, {"status": "won"}), ("lost leads", S, {"status": "lost"}),
    ("quoted leads", S, {"status": "quoted"}), ("contacted leads", S, {"status": "contacted"}),
    ("needs review leads", S, {"needs_review": True}), ("today leads", S, {"created_within_days": 1}),
    ("aaj ki leads", S, {"created_within_days": 1}), ("this week leads", S, {"created_within_days": 7}),
    ("Ali Khan ki detail", D, {"identifier": "Ali Khan"}), ("details of Sana", D, {"identifier": "Sana"}),
    ("Bilal Ahmed ki tafseel", D, {"identifier": "Bilal Ahmed"}), ("L12 details", D, {"identifier": "L12"}),
    ("timeline of Ali Khan", A, {"identifier": "Ali Khan"}), ("Sana ki history", A, {"identifier": "Sana"}),
    ("hello", None, {}), ("shukriya", None, {}), ("cricketer babar azam", None, {}), ("solar panel kya hota hai", None, {}),
]


def score() -> list[tuple]:
    wrong = []
    for question, tool, args in CASES:
        got = offline_plan(question)
        if got != ((tool, args) if tool else None):
            wrong.append((question, got))
    return wrong


def matches(message: dict, tool: str | None, args: dict) -> bool:
    """Did the model pick the expected tool with at least the expected filters?"""
    calls = message.get("tool_calls") or []
    if not calls or tool is None:
        return tool is None and not calls
    fn = calls[0]["function"]
    got = {k: str(v).lower() for k, v in json.loads(fn.get("arguments") or "{}").items()}
    if "city" in args and "city" not in got:
        got["city"] = got.get("query", "")
    return fn["name"] == tool and all(got.get(k) == str(v).lower() for k, v in args.items())


def live(settings, client=None, pause: float = 8.0) -> list[tuple]:
    """Ask the real model. Only these test questions are sent, no database content.

    pause keeps the run under the free plan's tokens-per-minute limit (about 9 minutes in total).
    """
    wrong = []
    for question, tool, args in CASES:
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
        for attempt in range(4):
            try:
                reply = _call_model(settings, messages, client)
                break
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (401, 403, 404):
                    raise SystemExit(f"API refused ({e.response.status_code}): check CHAT_API_KEY and CHAT_MODEL") from None
                reply = {"error": e.response.status_code}
                time.sleep(pause * (attempt + 2))
            except httpx.HTTPError as e:
                reply = {"error": type(e).__name__}
                time.sleep(pause)
        print('.', end='', flush=True)
        if "error" in reply or not matches(reply, tool, args):
            got = reply.get("error") or [c["function"] for c in reply.get("tool_calls") or []]
            wrong.append((question, got))
        time.sleep(pause)
    return wrong


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--live" in sys.argv:
        settings = Settings.from_env()
        if not settings.chat_api_key:
            raise SystemExit("Put CHAT_API_KEY=... in .env first")
        print(f"model {settings.chat_model}, {len(CASES)} questions, about 9 minutes")
        misses = live(settings)
    else:
        misses = score()
    for question, got in misses:
        print("MISS", question, got)
    print(f"{len(CASES) - len(misses)}/{len(CASES)}")

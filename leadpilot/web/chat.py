"""Assistant page and JSON endpoint."""
from __future__ import annotations

import sqlalchemy as sa
from flask import current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..ai.assistant import answer, as_history_text
from ..db import ChatMessage, read_session, write_session
from .common import lp


def _history(limit: int) -> list[dict]:
    with read_session(lp().engine) as s:
        rows = s.scalars(sa.select(ChatMessage).where(ChatMessage.user_id == current_user.id)
                         .order_by(ChatMessage.id.desc()).limit(limit)).all()
    return [{"role": r.role, "content": r.content} for r in reversed(rows)]


def register(app, ui, limiter):
    @ui.get("/chat")
    @login_required
    def chat():
        return render_template("chat.html", history=_history(50), ai_ready=bool(lp().settings.chat_api_key))

    @ui.post("/api/chat")
    @login_required
    @limiter.limit("15 per minute;200 per hour")
    def chat_api():
        payload = request.get_json(silent=True)
        question = payload.get("question") if isinstance(payload, dict) else None
        if not isinstance(question, str) or not question.strip():
            return jsonify(ok=False, error="Please type a question."), 400
        question = question.strip()
        if len(question) > 2000:
            return jsonify(ok=False, error="Questions are limited to 2000 characters."), 400
        try:
            result = answer(lp().settings, lp().engine, current_user, question, _history(12))
            with write_session(lp().engine) as s:
                s.add(ChatMessage(user_id=current_user.id, role="user", content=question))
                s.add(ChatMessage(user_id=current_user.id, role="assistant", content=as_history_text(result)))
        except Exception:
            current_app.logger.exception("Chat failed")
            return jsonify(ok=False, error="The assistant could not process that question."), 500
        return jsonify(ok=True, **result)

    @ui.post("/chat/clear")
    @login_required
    def chat_clear():
        with write_session(lp().engine) as s:
            s.execute(sa.delete(ChatMessage).where(ChatMessage.user_id == current_user.id))
        return redirect(url_for("ui.chat"))

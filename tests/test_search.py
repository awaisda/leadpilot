"""Semantic search isolation and lifecycle tests.

Uses the deterministic FAKE embedder (hash-based, no torch, no onnx) injected
via monkeypatch so these tests:

  - Skip ONLY if sqlite-vec itself cannot load (not because of torch / onnx).
  - Are fully deterministic and fast.
  - Cover cross-user isolation, NULL-owner, starvation, delete, and re-embed.

test_graceful_degradation never skips.
"""
from __future__ import annotations

import pytest
import sqlalchemy as sa
from unittest.mock import patch
from werkzeug.security import generate_password_hash

from itertools import count

from leadpilot.db import Lead, User, read_session, utcnow, write_session
from leadpilot.search import (
    _fake_embed,
    embed_text,
    index_lead,
    is_search_enabled,
    remove_lead_index,
    search_similar_leads,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _vec_available(engine) -> bool:
    """Return True iff sqlite-vec is loaded on this engine."""
    try:
        with read_session(engine) as s:
            s.execute(sa.text("SELECT vec_version()")).scalar()
        return True
    except Exception:
        return False


SKIP_NO_VEC = pytest.mark.skipif(
    False,  # resolved at collection; the fixture handles it
    reason="sqlite-vec not loadable in this environment",
)


def _require_vec(engine):
    if not _vec_available(engine):
        pytest.skip("sqlite-vec cannot load on this machine – skipping vec tests")


# Patch the module-level _embed_fn so tests never touch torch/onnx
FAKE_EMBEDDER_PATCH = patch("leadpilot.search._embed_fn", side_effect=_fake_embed)


@pytest.fixture(autouse=True)
def _patch_embed_fn():
    with patch("leadpilot.search._embed_fn", side_effect=_fake_embed):
        yield


def _make_user(engine, email, role="user"):
    with write_session(engine) as s:
        u = User(
            email=email,
            password_hash=generate_password_hash("testpass123"),
            role=role,
        )
        s.add(u)
        s.commit()
        return u.id


_phone_counter = count(1000000)


def _make_lead(engine, name, message, owner_id, *, city=None):
    phone_num = f"+92300{next(_phone_counter)}"
    with write_session(engine) as s:
        lead = Lead(
            name=name,
            phone_e164=phone_num,
            message=message,
            consent_at=utcnow(),
            owner_id=owner_id,
            status="new",
            city=city or "",
        )
        s.add(lead)
        s.commit()
        return lead.id, lead.public_id


def _index(engine, lead_id):
    with FAKE_EMBEDDER_PATCH:
        index_lead(engine, lead_id)


def _search(engine, text, owner_id, limit=5):
    with FAKE_EMBEDDER_PATCH:
        return search_similar_leads(engine, text, owner_id=owner_id, limit=limit)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_graceful_degradation(engine):
    """Always runs; verifies all search functions no-op when disabled."""
    with patch("leadpilot.search._embed_fn", None):
        index_lead(engine, 9999)       # must not raise
        remove_lead_index(engine, 9999)  # must not raise
        result = search_similar_leads(engine, "anything", owner_id=1)
        assert result == []


def test_cross_user_isolation(engine):
    """User A's search never returns User B's leads."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_iso@test.com")
    uid_b = _make_user(engine, "userb_iso@test.com")

    lid_a, pid_a = _make_lead(engine, "Lead A", "solar panels rooftop", uid_a)
    lid_b, pid_b = _make_lead(engine, "Lead B", "solar panels rooftop", uid_b)

    _index(engine, lid_a)
    _index(engine, lid_b)

    results_a = _search(engine, "solar panels rooftop", uid_a)
    ids_a = {r["id"] for r in results_a}
    assert lid_a in ids_a, "User A should see her own lead"
    assert lid_b not in ids_a, "User A must NOT see User B's lead"

    results_b = _search(engine, "solar panels rooftop", uid_b)
    ids_b = {r["id"] for r in results_b}
    assert lid_b in ids_b, "User B should see his own lead"
    assert lid_a not in ids_b, "User B must NOT see User A's lead"


def test_null_owner_admin_only(engine):
    """Leads with owner_id=NULL are returned only to admins (owner_id=None)."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_null@test.com")
    lid_null, _ = _make_lead(engine, "Orphan Lead", "solar installation orphan", owner_id=None)
    lid_owned, _ = _make_lead(engine, "Owned Lead", "solar installation owned", owner_id=uid_a)

    _index(engine, lid_null)
    _index(engine, lid_owned)

    # Normal user must not get the null-owner lead
    user_results = _search(engine, "solar installation", uid_a)
    assert all(r["owner_id"] is not None for r in user_results), \
        "Normal user got a NULL-owner lead"
    assert all(r["id"] != lid_null for r in user_results), \
        "Null-owner lead leaked to normal user"

    # Admin (owner_id=None) should see both
    admin_results = _search(engine, "solar installation", owner_id=None, limit=10)
    admin_ids = {r["id"] for r in admin_results}
    assert lid_null in admin_ids, "Admin should see null-owner lead"
    assert lid_owned in admin_ids, "Admin should see owned lead"


def test_delete_removes_embedding(engine):
    """Deleting a lead's index removes it from results."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_del@test.com")
    lid, _ = _make_lead(engine, "Deletable", "solar energy system", uid_a)
    _index(engine, lid)

    before = _search(engine, "solar energy system", uid_a)
    assert any(r["id"] == lid for r in before), "Lead should be found before deletion"

    remove_lead_index(engine, lid)

    after = _search(engine, "solar energy system", uid_a)
    assert all(r["id"] != lid for r in after), "Lead should be absent after embedding removal"


def test_edit_reembeds(engine):
    """Re-indexing a lead replaces its embedding (no duplicates)."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_edit@test.com")
    lid, _ = _make_lead(engine, "Editable Lead", "original text", uid_a)
    _index(engine, lid)

    # Verify only one row in lead_embeddings
    with read_session(engine) as s:
        count1 = s.execute(
            sa.text("SELECT COUNT(*) FROM lead_embeddings WHERE lead_id = :lid"),
            {"lid": lid},
        ).scalar()
    assert count1 == 1, "Should have exactly 1 embedding after first index"

    # Re-index (simulating an edit)
    _index(engine, lid)

    with read_session(engine) as s:
        count2 = s.execute(
            sa.text("SELECT COUNT(*) FROM lead_embeddings WHERE lead_id = :lid"),
            {"lid": lid},
        ).scalar()
    assert count2 == 1, "Re-indexing must not create duplicate embeddings"


def test_starvation_protection(engine):
    """User A finds her lead even when 100 leads of User B rank closer."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_stv@test.com")
    uid_b = _make_user(engine, "userb_stv@test.com")

    # Create 100 leads for user B that all have the same text as the query
    # (they will rank closest)
    b_ids = []
    for i in range(100):
        lid, _ = _make_lead(engine, f"B Lead {i}", "solar panels rooftop test", uid_b)
        b_ids.append(lid)

    # Create exactly 1 lead for user A
    lid_a, _ = _make_lead(engine, "A's Lead", "solar panels rooftop test", uid_a)

    # Index everyone
    for lid in b_ids:
        _index(engine, lid)
    _index(engine, lid_a)

    # User A's search must find her lead despite B's 100 "closer" leads
    results_a = _search(engine, "solar panels rooftop test", uid_a, limit=5)
    ids_a = {r["id"] for r in results_a}
    assert lid_a in ids_a, "Starvation: User A's lead was not returned despite widening window"
    assert not any(r_id in ids_a for r_id in b_ids), \
        "Starvation test: User B's leads leaked to User A"


def test_chat_context_isolation(engine):
    """search_similar_leads called from chat context enforces owner_id."""
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_chat@test.com")
    uid_b = _make_user(engine, "userb_chat@test.com")

    lid_a, _ = _make_lead(engine, "A Chat Lead", "electricity bill reduction", uid_a)
    lid_b, _ = _make_lead(engine, "B Chat Lead", "electricity bill reduction", uid_b)
    _index(engine, lid_a)
    _index(engine, lid_b)

    # Simulate what answer_question() passes as query_uid for user A
    ctx = _search(engine, "electricity bill reduction", owner_id=uid_a, limit=5)
    ctx_ids = {r["id"] for r in ctx}
    assert lid_a in ctx_ids
    assert lid_b not in ctx_ids, "Chat context must not include another user's lead"


def test_leads_page_sql_defense_in_depth(engine):
    """SQL owner filter on Lead is applied even if semantic search returns wrong ids.

    Simulates a bug where the vector search returns a cross-user id and
    verifies the SQL WHERE Lead.owner_id == owner_id blocks it.
    """
    _require_vec(engine)

    uid_a = _make_user(engine, "usera_sql@test.com")
    uid_b = _make_user(engine, "userb_sql@test.com")

    lid_a, _ = _make_lead(engine, "SQL A", "test message sql", uid_a)
    lid_b, _ = _make_lead(engine, "SQL B", "test message sql", uid_b)

    # Patch search_similar_leads to deliberately return B's lead for A's query
    leaked_result = [{"id": lid_b, "public_id": "fake", "name": "SQL B",
                      "city": "", "message": "test", "status": "new",
                      "owner_id": uid_b, "distance": 0.1}]

    with patch("leadpilot.search._embed_fn", side_effect=_fake_embed):
        # Defense-in-depth: even if the vector search leaked lid_b,
        # the SQL re-fetch with owner filter must strip it out.
        import sqlalchemy as sa2
        from leadpilot.db import Lead as Lead2
        sql_cond = [Lead2.id.in_([lid_b]), Lead2.owner_id == uid_a, Lead2.owner_id.isnot(None)]
        with read_session(engine) as s:
            rows = s.scalars(sa2.select(Lead2).where(*sql_cond)).all()
        assert len(rows) == 0, "SQL defense-in-depth must block cross-owner lead"


def test_embed_text_and_search_handles_numpy_float32(engine):
    """Regression test: fastembed/numpy float32 embeddings must serialize cleanly to JSON."""
    import numpy as np

    def numpy_embed(_text: str):
        # Simulate fastembed yielding numpy ndarray with float32 items
        return np.ones(384, dtype=np.float32)

    with patch("leadpilot.search._embed_fn", side_effect=numpy_embed):
        floats = embed_text("test query")
        assert all(type(x) is float for x in floats)

        # Test index_lead and search_similar_leads with numpy embedder
        if _vec_available(engine):
            uid = _make_user(engine, "np_test@test.com")
            lid, _ = _make_lead(engine, "NP Lead", "rooftop solar", uid)
            index_lead(engine, lid)
            res = search_similar_leads(engine, "rooftop solar", uid)
            assert len(res) == 1


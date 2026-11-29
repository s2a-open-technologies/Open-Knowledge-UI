# ruff: noqa: F811  (pytest-Fixtures werden importiert und als Argument genutzt)
"""Chatarchiv: automatische Frist (Admin-Einstellung), manuelles Archivieren, Wiederherstellen."""

import pytest

from app.auth import audit
from app.chat import archive, retention
from app.core.database_service import get_db_service
from tests.test_access import add_user, client_for
from tests.test_privacy import _age_session  # noqa: F401
from tests.web import make_app


@pytest.fixture
def app(db):
    return make_app()


def _ids(client, archived=False):
    suffix = "?archived=true" if archived else ""
    return {s["id"] for s in client.get(f"/api/sessions{suffix}").json()}


def test_archive_is_off_by_default(db):
    alice = add_user(db, "alice", "user")
    sid = db.create_session("Alt", user_id=alice["id"]).id
    _age_session(db, sid, 5000)
    assert archive.load_settings() == {"chat_archive_days": 0}
    assert archive.archive_stale() == 0
    assert db.get_chat_session(sid).archived_at is None


def test_old_chats_are_archived_and_recent_ones_stay(db, app):
    alice = add_user(db, "alice", "user")
    old = db.create_session("Alt", user_id=alice["id"]).id
    new = db.create_session("Neu", user_id=alice["id"]).id
    _age_session(db, old, 40)
    _age_session(db, new, 2)
    before = db.get_chat_session(old).updated_at

    archive.save_settings({"chat_archive_days": 30})
    assert archive.archive_stale() == 1
    assert archive.archive_stale() == 0  # idempotent

    c = client_for(app, alice)
    assert _ids(c) == {new}
    assert _ids(c, archived=True) == {old}
    # updated_at bleibt, sonst verschiebt das Archivieren die Loeschfrist
    assert db.get_chat_session(old).updated_at == before


def test_manual_archive_unarchive_and_new_message_restores(db, app):
    alice = add_user(db, "alice", "user")
    c = client_for(app, alice)
    sid = db.create_session("Chat", user_id=alice["id"]).id

    assert c.post(f"/api/sessions/{sid}/archive").status_code == 200
    assert _ids(c) == set() and _ids(c, archived=True) == {sid}
    # archivierte Chats bleiben lesbar
    assert c.get(f"/api/sessions/{sid}").status_code == 200

    assert c.post(f"/api/sessions/{sid}/unarchive").status_code == 200
    assert _ids(c) == {sid}

    c.post(f"/api/sessions/{sid}/archive")
    db.save_message(sid, "user", "Hallo")
    assert _ids(c) == {sid}


def test_other_users_cannot_archive_a_chat(db, app):
    alice = add_user(db, "alice", "user")
    bob = add_user(db, "bob", "user")
    sid = db.create_session("Privat", user_id=alice["id"]).id
    cb = client_for(app, bob)
    assert cb.post(f"/api/sessions/{sid}/archive").status_code == 404
    assert cb.post(f"/api/sessions/{sid}/unarchive").status_code == 404
    assert db.get_chat_session(sid).archived_at is None


def test_admin_route_validates_and_is_audited(db, app):
    admin_user = add_user(db, "chef", "admin")
    user = add_user(db, "alice", "user")
    c = client_for(app, admin_user)

    assert c.get("/api/admin/archive").json() == {"chat_archive_days": 0}
    assert c.put("/api/admin/archive", json={"chat_archive_days": 14}).json() == {
        "chat_archive_days": 14
    }
    event = next(e for e in audit.list_events() if e["action"] == "config_change")
    assert event["object_type"] == "admin/archive"
    for bad in (-1, 99999, "abc"):
        assert c.put("/api/admin/archive", json={"chat_archive_days": bad}).status_code == 400
    assert client_for(app, user).put(
        "/api/admin/archive", json={"chat_archive_days": 1}
    ).status_code == 403


def test_archive_period_must_be_shorter_than_retention(db):
    retention.save_settings({"chat_retention_days": 30})
    with pytest.raises(archive.ArchiveConfigError):
        archive.save_settings({"chat_archive_days": 30})
    archive.save_settings({"chat_archive_days": 29})
    with pytest.raises(retention.RetentionConfigError):
        retention.save_settings({"chat_retention_days": 29})
    retention.save_settings({"chat_retention_days": 0})  # aus ist immer erlaubt


def test_archived_chats_are_part_of_the_export(db):
    from app.chat.data_export import build_export

    alice = add_user(db, "alice", "user")
    sid = db.create_session("Archiviert", user_id=alice["id"]).id
    db.save_message(sid, "user", "Inhalt")
    db.set_session_archived(sid, alice["id"], True)
    export = build_export(alice["id"])
    assert "Archiviert" in str(export)
    assert get_db_service().get_chat_session(sid).archived_at is not None

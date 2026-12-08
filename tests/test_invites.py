"""Invite links and self-chosen passcodes: the owner makes a one-time, expiring link; the friend picks their own
passcode (stored as argon2, never in plain text); bad links count toward the same 5-try lockout; friends can change
their passcode in Settings."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as backend  # noqa: E402
import users  # noqa: E402
from test_api import client  # noqa: E402,F401
from test_users import ALEX, OWN, two  # noqa: E402,F401

NEW = "my own passcode 1"


def invite(client, name="Sam", hours=72, headers=OWN):
    return client.post("/api/invites", json={"name": name, "hours": hours}, headers=headers)


def test_owner_makes_a_link_and_the_friend_picks_their_passcode(two):
    client, *_ = two
    r = invite(client)
    assert r.status_code == 200
    token = r.json()["token"]
    assert len(token) >= 30 and r.json()["id"] == "sam"
    stored = backend.INVITES_FILE.read_text()
    assert token not in stored  # only a hash of the link is kept
    assert client.post("/api/invite/check", json={"token": token}).json()["name"] == "Sam"
    r = client.post("/api/invite/redeem", json={"token": token, "passcode": NEW})
    assert r.status_code == 200 and r.json()["user"] == {"id": "sam", "name": "Sam", "admin": False}
    sam = next(p for p in users.load(backend.USERS_FILE) if p["id"] == "sam")
    assert sam["hash"].startswith("$argon2") and NEW not in backend.USERS_FILE.read_text()
    assert sam["quota_mb"] == users.DEFAULT_QUOTA_MB and sam["max_upload_mb"] == users.DEFAULT_UPLOAD_MB
    me = client.get("/api/auth-check", headers={"X-QT-Key": NEW}).json()["user"]
    assert me["id"] == "sam" and client.get("/api/library", headers={"X-QT-Key": NEW}).json()["songs"] == []


def test_a_link_works_only_once(two):
    client, *_ = two
    token = invite(client).json()["token"]
    assert client.post("/api/invite/redeem", json={"token": token, "passcode": NEW}).status_code == 200
    again = client.post("/api/invite/redeem", json={"token": token, "passcode": "another one 22"})
    assert again.status_code == 404 and "expired or was already used" in again.json()["detail"]
    assert client.post("/api/invite/check", json={"token": token}).status_code == 404
    assert client.get("/api/auth-check", headers={"X-QT-Key": NEW}).status_code == 200


def test_links_expire(two, monkeypatch):
    client, *_ = two
    token = invite(client, hours=1).json()["token"]
    real = time.time
    monkeypatch.setattr(users.time, "time", lambda: real() + 3601)
    assert client.post("/api/invite/redeem", json={"token": token, "passcode": NEW}).status_code == 404
    assert [p["id"] for p in users.load(backend.USERS_FILE)] == ["alex"]


def test_only_the_owner_can_make_or_see_invites(two):
    client, *_ = two
    assert invite(client, headers=ALEX).status_code == 403
    assert client.get("/api/invites", headers=ALEX).status_code == 403
    assert invite(client, headers={}).status_code == 401
    invite(client, "Sam")
    assert [i["id"] for i in client.get("/api/invites", headers=OWN).json()["invites"]] == ["sam"]
    assert "token" not in json.dumps(client.get("/api/invites", headers=OWN).json())
    assert client.delete("/api/invites/sam", headers=OWN).status_code == 200
    assert client.get("/api/invites", headers=OWN).json()["invites"] == []


def test_invite_rules(two):
    client, *_ = two
    assert invite(client, "Alex").status_code == 400  # already has a passcode
    assert invite(client, "owner").status_code == 400
    assert invite(client, "Sam", hours=24 * 30).status_code == 400
    first = invite(client, "Sam").json()["token"]
    second = invite(client, "Sam").json()["token"]  # a new link for the same person replaces the old one
    assert client.post("/api/invite/check", json={"token": first}).status_code == 404
    assert client.post("/api/invite/check", json={"token": second}).status_code == 200


@pytest.mark.parametrize("passcode,why", [
    ("short", "at least 8"), ("x" * 129, "at most"), (" padded passcode ", "space"),
    ("ownerkey1", "different"), ("alexkey123", "different"),  # someone else's: refused without saying whose
])
def test_weak_or_taken_passcodes_are_refused_and_the_link_still_works(two, passcode, why):
    client, *_ = two
    token = invite(client).json()["token"]
    r = client.post("/api/invite/redeem", json={"token": token, "passcode": passcode})
    assert r.status_code == 400 and why in r.json()["detail"]
    assert "alex" not in r.json()["detail"].lower() and "owner" not in r.json()["detail"].lower()
    assert client.post("/api/invite/redeem", json={"token": token, "passcode": NEW}).status_code == 200


def test_bad_links_count_toward_the_same_lockout(two):
    client, *_ = two
    token = invite(client).json()["token"]
    for i in range(backend.MAX_FAILS):
        assert client.post("/api/invite/check", json={"token": f"guessed-token-{i:04d}"}).status_code == 404
    assert client.post("/api/invite/redeem", json={"token": token, "passcode": NEW}).status_code == 429  # even a good link waits
    assert client.get("/api/library", headers=OWN).status_code == 429  # one shared lockout for the address
    events = [e["event"] for e in backend.recent_activity()]
    assert events.count("invite_failed") == backend.MAX_FAILS and "lockout" in events
    assert "guessed-token" not in backend.ACTIVITY_FILE.read_text()


def test_invite_endpoints_take_no_uploads(two):
    client, *_ = two
    r = client.post("/api/invite/redeem", content=b"x" * (2 * 1024 * 1024), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_friend_changes_their_own_passcode(two):
    client, *_ = two
    r = client.post("/api/passcode", json={"current": "alexkey123", "new": NEW}, headers=ALEX)
    assert r.status_code == 200
    assert client.get("/api/library", headers=ALEX).status_code == 401  # the old one stops at once
    assert client.get("/api/auth-check", headers={"X-QT-Key": NEW}).json()["user"]["id"] == "alex"
    assert NEW not in backend.USERS_FILE.read_text()
    assert "passcode_changed" in [e["event"] for e in backend.recent_activity()]


def test_change_needs_the_current_passcode_and_counts_wrong_ones(two):
    client, *_ = two
    for _ in range(backend.MAX_FAILS):
        r = client.post("/api/passcode", json={"current": "not-it-at-all", "new": NEW}, headers=ALEX)
        assert r.status_code == 403
    assert client.post("/api/passcode", json={"current": "alexkey123", "new": NEW}, headers=ALEX).status_code == 429
    assert users.check_key(users.load(backend.USERS_FILE)[0]["hash"], "alexkey123")


def test_change_rules(two):
    client, *_ = two
    assert client.post("/api/passcode", json={"current": "alexkey123", "new": "short"}, headers=ALEX).status_code == 400
    assert client.post("/api/passcode", json={"current": "alexkey123", "new": "ownerkey1"}, headers=ALEX).status_code == 400
    assert client.post("/api/passcode", json={"current": "alexkey123", "new": "alexkey123"}, headers=ALEX).status_code == 400
    r = client.post("/api/passcode", json={"current": "ownerkey1", "new": NEW}, headers=OWN)
    assert r.status_code == 400 and "passcode.txt" in r.json()["detail"]


def test_command_line_invites(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("QT_PASSCODE", "ownerkey1")
    f, inv = tmp_path / "users.json", tmp_path / "invites.json"
    args = dict(users_file=f, stems_dir=tmp_path / "stems", library_dir=tmp_path / "library", invites_file=inv)
    assert users.main(["invite", "Sam", "--hours", "24", "--url", "https://<your-pc>.<your-tailnet>.ts.net/qt-stems.html"], **args) == 0
    out = capsys.readouterr().out
    token = out.split("#invite=")[1].split()[0]
    assert users.find_invite(inv, token)["id"] == "sam"
    assert users.main(["invites"], **args) == 0 and token not in capsys.readouterr().out
    friend = users.redeem_invite(inv, f, token, NEW, "ownerkey1")
    assert friend["id"] == "sam" and users.main(["invites"], **args) == 0 and "No pending" in capsys.readouterr().out
    assert users.main(["invite", "Sam"], **args) == 1  # already has a passcode
    users.main(["invite", "Bo"], **args)
    assert users.main(["cancel-invite", "bo"], **args) == 0 and users.load_invites(inv) == []

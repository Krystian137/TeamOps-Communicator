from extensions import db
from models import User
from tests.conftest import login_as


def test_landing_and_security_headers(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_first_registered_user_becomes_admin_and_second_is_member(client, app):
    r1 = client.post(
        "/register",
        data={"name": "FirstOwner", "email": "owner@test.dev", "password": "Password123!"},
        follow_redirects=True,
    )
    assert r1.status_code == 200
    client.get("/logout")

    r2 = client.post(
        "/register",
        data={"name": "SecondUser", "email": "member@test.dev", "password": "Password123!"},
        follow_redirects=True,
    )
    assert r2.status_code == 200

    with app.app_context():
        owner = User.query.filter_by(email="owner@test.dev").first()
        member = User.query.filter_by(email="member@test.dev").first()
        assert owner.is_admin is True
        assert member.is_admin is False


def test_duplicate_username_registration_is_handled_gracefully(client, users):
    resp = client.post(
        "/register",
        data={"name": "alice", "email": "new_alice@test.dev", "password": "Password123!"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert User.query.filter_by(email="new_alice@test.dev").first() is None


def test_anonymous_cannot_access_protected_routes(client):
    for path in ["/home", "/admin", "/analytics", "/get_registered_users", "/api/v1/analytics/overview"]:
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_member_blocked_from_admin_endpoints(client, users, sample_channel):
    login_as(client, "alice@test.dev")

    assert client.get("/admin").status_code == 302
    assert client.get("/add_task").status_code == 302
    assert client.get("/get_registered_users", headers={"Accept": "application/json"}).status_code == 302
    assert client.post(f"/admin/toggle_admin/{users['bob'].id}").status_code == 302
    assert client.post(f"/admin/delete_user/{users['bob'].id}").status_code == 302
    assert client.delete(f"/delete_task/{sample_channel['channel'].id}").status_code == 302


def test_admin_can_toggle_role_and_cannot_self_delete(client, users):
    login_as(client, "admin@test.dev")

    # Toggle bob -> admin -> member
    resp = client.post(f"/admin/toggle_admin/{users['bob'].id}", follow_redirects=True)
    assert resp.status_code == 200
    assert db.session.get(User, users["bob"].id).is_admin is True

    client.post(f"/admin/toggle_admin/{users['bob'].id}", follow_redirects=True)
    assert db.session.get(User, users["bob"].id).is_admin is False

    # Self-delete is blocked
    client.post(f"/admin/delete_user/{users['admin'].id}", follow_redirects=True)
    assert db.session.get(User, users["admin"].id) is not None


def test_idor_channel_and_report_isolation(client, users, sample_channel):
    # Bob is NOT assigned to Alpha Ops channel
    login_as(client, "bob@test.dev")
    ch_id = sample_channel["channel"].id
    task_id = sample_channel["task"].id
    item_id = sample_channel["items"][0].id

    assert client.get(f"/get_channel_tasks/{ch_id}").status_code == 403
    assert client.post(f"/complete_checklist_item/{item_id}").status_code == 403
    assert client.get(f"/home?channel_id={ch_id}").status_code == 302
    assert client.get(f"/task/{task_id}").status_code == 302

    # Bob cannot inspect Alice's private user report
    assert client.get(f"/user_report/{users['alice'].id}").status_code == 302
    # Bob CAN inspect his own user report
    assert client.get(f"/user_report/{users['bob'].id}").status_code == 200

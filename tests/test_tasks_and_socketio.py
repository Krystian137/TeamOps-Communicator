from extensions import db, socketio
from models import Channel, ChecklistItem, Message, Task
from tests.conftest import login_as


def test_add_task_handles_duplicate_titles_and_creates_unique_channels(client, users):
    login_as(client, "admin@test.dev")

    for _ in range(2):
        resp = client.post(
            "/add_task",
            data={
                "title": "Sprint Sync",
                "description": "Weekly operational sync",
                "checklist-0": "Prepare KPIs",
                "checklist-1": "Review blockers",
                "users": [str(users["alice"].id)],
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200

    channels = Channel.query.filter(Channel.name.like("Channel: Sprint Sync%")).all()
    assert len(channels) == 2
    assert len({c.name for c in channels}) == 2


def test_checklist_completion_toggle_and_task_detail_view(client, users, sample_channel):
    login_as(client, "alice@test.dev")
    item_id = sample_channel["items"][0].id
    task_id = sample_channel["task"].id

    r1 = client.post(f"/complete_checklist_item/{item_id}")
    assert r1.status_code == 200
    assert r1.get_json()["is_completed"] is True
    item = db.session.get(ChecklistItem, item_id)
    assert item.completed_by_id == users["alice"].id
    assert item.completed_at is not None

    # Toggle back to incomplete
    r2 = client.post(f"/complete_checklist_item/{item_id}")
    assert r2.status_code == 200
    assert r2.get_json()["is_completed"] is False

    # Task detail view & comment submission (previously crashed with AttributeError/TemplateNotFound)
    r_view = client.get(f"/task/{task_id}")
    assert r_view.status_code == 200
    r_post = client.post(f"/task/{task_id}", data={"content": "Task update note"}, follow_redirects=True)
    assert r_post.status_code == 200
    assert b"Task update note" in r_post.data


def test_delete_channel_cascades_tasks_checklists_and_messages(client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    msg = Message(content="Temp message", user_id=users["alice"].id, channel_id=ch_id)
    db.session.add(msg)
    db.session.commit()

    login_as(client, "admin@test.dev")
    resp = client.delete(f"/delete_task/{ch_id}")
    assert resp.status_code == 200
    assert resp.get_json()["success"] is True

    assert db.session.get(Channel, ch_id) is None
    assert Task.query.filter_by(channel_id=ch_id).count() == 0
    assert Message.query.filter_by(channel_id=ch_id).count() == 0
    assert ChecklistItem.query.count() == 0


def test_socketio_enforces_authenticated_username_no_spoofing(app, client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    login_as(client, "alice@test.dev")

    sio_alice = socketio.test_client(app, flask_test_client=client)
    sio_alice.emit("join_room", {"room": ch_id})
    sio_alice.emit("send_message", {"room": ch_id, "username": "admin_user", "msg": "Hello team"})

    received = sio_alice.get_received()
    msg_events = [e for e in received if e["name"] == "message"]
    assert len(msg_events) == 1
    raw_args = msg_events[0]["args"]
    payload = raw_args[0] if isinstance(raw_args, list) else raw_args
    assert payload["username"] == "alice"  # Server enforces authenticated current_user!
    assert payload["user_id"] == users["alice"].id
    assert payload["id"] is not None
    sio_alice.disconnect()


def test_socketio_blocks_unassigned_user_from_private_channel(app, client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    login_as(client, "bob@test.dev")

    sio_bob = socketio.test_client(app, flask_test_client=client)
    sio_bob.emit("send_message", {"room": ch_id, "msg": "Intruder message"})
    bob_received = sio_bob.get_received()
    assert any(e["name"] == "error" for e in bob_received)
    assert Message.query.filter_by(content="Intruder message").first() is None
    sio_bob.disconnect()


def test_message_edit_and_delete_permissions(client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    msg = Message(content="Original text", user_id=users["alice"].id, channel_id=ch_id)
    db.session.add(msg)
    db.session.commit()

    # Bob cannot edit or delete Alice's message
    login_as(client, "bob@test.dev")
    assert client.post(f"/edit_message/{msg.id}", json={"content": "Hacked"}).status_code == 403
    assert client.post(f"/delete_message/{msg.id}").status_code == 403

    # Alice can edit & delete her own message
    client.get("/logout")
    login_as(client, "alice@test.dev")
    r_edit = client.post(f"/edit_message/{msg.id}", json={"content": "Updated text"})
    assert r_edit.status_code == 200
    assert db.session.get(Message, msg.id).content == "Updated text"

    r_del = client.post(f"/delete_message/{msg.id}")
    assert r_del.status_code == 200
    assert db.session.get(Message, msg.id) is None


def test_socketio_blocks_member_from_adding_channel_users(app, client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    login_as(client, "alice@test.dev")

    sio_alice = socketio.test_client(app, flask_test_client=client)
    sio_alice.emit("add_user_to_channel", {"room": ch_id, "user_id": users["bob"].id})
    events = sio_alice.get_received()
    assert any(e["name"] == "error" for e in events)
    assert users["bob"] not in sample_channel["task"].assigned_users
    sio_alice.disconnect()


def test_socketio_allows_admin_to_add_and_remove_channel_users(app, client, users, sample_channel):
    ch_id = sample_channel["channel"].id
    login_as(client, "admin@test.dev")

    sio_admin = socketio.test_client(app, flask_test_client=client)
    sio_admin.emit("join_room", {"room": ch_id})
    sio_admin.emit("add_user_to_channel", {"room": ch_id, "user_id": users["bob"].id})
    added_events = sio_admin.get_received()
    assert any(e["name"] == "user_added_to_channel" for e in added_events)
    assert users["bob"] in sample_channel["task"].assigned_users

    sio_admin.emit("remove_user_from_channel", {"channel_id": ch_id, "user_id": users["bob"].id})
    removed_events = sio_admin.get_received()
    assert any(e["name"] == "user_removed_from_channel" for e in removed_events)
    assert users["bob"] not in sample_channel["task"].assigned_users
    sio_admin.disconnect()

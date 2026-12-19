import pytest
from werkzeug.security import generate_password_hash

from config import TestingConfig
from extensions import db
from main import create_app
from models import Channel, ChecklistItem, Task, User


@pytest.fixture()
def app():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def users(app):
    pw = generate_password_hash("Password123!", method="pbkdf2:sha256", salt_length=8)
    admin = User(username="admin_user", email="admin@test.dev", password=pw, is_admin=True)
    alice = User(username="alice", email="alice@test.dev", password=pw, is_admin=False)
    bob = User(username="bob", email="bob@test.dev", password=pw, is_admin=False)
    db.session.add_all([admin, alice, bob])
    db.session.commit()
    return {"admin": admin, "alice": alice, "bob": bob}


@pytest.fixture()
def sample_channel(app, users):
    ch = Channel(name="Channel: Alpha Ops", description="Alpha channel")
    db.session.add(ch)
    db.session.flush()

    task = Task(title="Alpha Task", description="Complete alpha pipeline", channel_id=ch.id)
    task.assigned_users.append(users["alice"])
    item1 = ChecklistItem(description="Step 1", task=task)
    item2 = ChecklistItem(description="Step 2", task=task)
    db.session.add_all([task, item1, item2])
    db.session.commit()
    return {"channel": ch, "task": task, "items": [item1, item2]}


def login_as(client, email: str, password: str = "Password123!"):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )

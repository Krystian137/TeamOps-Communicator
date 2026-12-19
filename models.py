from datetime import datetime, timezone
from flask_login import UserMixin
from extensions import db


def utcnow() -> datetime:
    """Return current UTC timestamp as naive datetime for consistent SQLite comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


task_user = db.Table(
    "task_user",
    db.Column("user_id", db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
    db.Column("task_id", db.Integer, db.ForeignKey("task.id", ondelete="CASCADE"), primary_key=True),
)


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), nullable=False, unique=True)
    email = db.Column(db.String(150), nullable=False, unique=True)
    password = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    tasks = db.relationship("Task", secondary=task_user, back_populates="assigned_users")
    messages = db.relationship("Message", back_populates="user", lazy=True)
    completed_checklist_items = db.relationship(
        "ChecklistItem",
        back_populates="completed_by",
        lazy=True,
    )


class Channel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    description = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    tasks = db.relationship(
        "Task",
        back_populates="channel",
        cascade="all, delete-orphan",
        lazy=True,
    )
    messages = db.relationship(
        "Message",
        back_populates="channel",
        cascade="all, delete-orphan",
        lazy=True,
    )


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("channel.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    channel = db.relationship("Channel", back_populates="tasks")
    checklist = db.relationship(
        "ChecklistItem",
        back_populates="task",
        cascade="all, delete-orphan",
        lazy=True,
    )
    assigned_users = db.relationship("User", secondary=task_user, back_populates="tasks")
    messages = db.relationship(
        "Message",
        back_populates="task",
        cascade="all, delete-orphan",
        lazy=True,
    )


class ChecklistItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(255), nullable=False)
    is_completed = db.Column(db.Boolean, default=False, nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey("task.id", ondelete="CASCADE"), nullable=False)
    completed_by_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    task = db.relationship("Task", back_populates="checklist")
    completed_by = db.relationship("User", back_populates="completed_checklist_items")


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    task_id = db.Column(db.Integer, db.ForeignKey("task.id", ondelete="CASCADE"), nullable=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("channel.id", ondelete="CASCADE"), nullable=True)

    user = db.relationship("User", back_populates="messages")
    task = db.relationship("Task", back_populates="messages")
    channel = db.relationship("Channel", back_populates="messages")

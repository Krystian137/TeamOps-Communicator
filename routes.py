from datetime import datetime
from functools import wraps

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from flask_socketio import emit, join_room, leave_room
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from analytics import (
    export_analytics_csv,
    export_analytics_excel,
    get_monthly_checklist_report,
    get_team_overview,
)
from extensions import db, socketio
from forms import AddTaskForm, LoginForm, MessageForm, RegisterForm
from models import Channel, ChecklistItem, Message, Task, User, utcnow

main = Blueprint("main", __name__)


# ───────────────────────── ACCESS HELPERS ─────────────────────────


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"success": False, "error": "Admin privileges required."}), 403
            flash("Brak uprawnień administratora.")
            return redirect(url_for("main.home"))
        return fn(*args, **kwargs)

    return wrapper


def user_has_channel_access(user: User, channel: Channel | None) -> bool:
    if not user or not user.is_authenticated or channel is None:
        return False
    if user.is_admin:
        return True
    return any(user in task.assigned_users for task in channel.tasks)


def get_accessible_channels(user: User) -> list[Channel]:
    if user.is_admin:
        return Channel.query.order_by(Channel.id.asc()).all()
    user_tasks = (
        Task.query.filter(Task.assigned_users.any(id=user.id))
        .options(joinedload(Task.channel))
        .all()
    )
    seen = {}
    for task in user_tasks:
        if task.channel:
            seen[task.channel.id] = task.channel
    return sorted(seen.values(), key=lambda c: c.id)


def get_users_in_channel(channel_id: int) -> list[User]:
    channel_tasks = (
        Task.query.filter_by(channel_id=channel_id)
        .options(joinedload(Task.assigned_users))
        .all()
    )
    users_by_id = {}
    for task in channel_tasks:
        for user in task.assigned_users:
            users_by_id[user.id] = user
    return sorted(users_by_id.values(), key=lambda u: u.username.lower())


def serialize_user(user: User, include_email: bool = False) -> dict:
    payload = {"id": user.id, "username": user.username, "is_admin": user.is_admin}
    if include_email:
        payload["email"] = user.email
    return payload


def create_unique_channel(title: str) -> int:
    base_name = f"Channel: {title.strip()}"[:140]
    candidate = base_name
    counter = 2
    while Channel.query.filter_by(name=candidate).first() is not None:
        candidate = f"{base_name[:132]} #{counter}"
        counter += 1

    new_channel = Channel(name=candidate, description=f"Kanał operacyjny dla zadania: {title.strip()}"[:290])
    db.session.add(new_channel)
    db.session.flush()
    return new_channel.id


# ───────────────────────── AUTH & LANDING ─────────────────────────


@main.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    return render_template("index.html")


@main.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password, form.password.data):
            flash("Nieprawidłowy adres email lub hasło.")
            return redirect(url_for("main.login"))

        login_user(user)
        return redirect(url_for("main.home"))
    return render_template("login.html", form=form)


@main.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        username = form.name.data.strip()

        if User.query.filter_by(email=email).first():
            flash("Konto z tym adresem email już istnieje — zaloguj się.")
            return redirect(url_for("main.login"))

        if User.query.filter_by(username=username).first():
            flash("Ta nazwa użytkownika jest już zajęta. Wybierz inną.")
            return redirect(url_for("main.register"))

        # First registered account becomes admin automatically for smooth local setup
        is_first_user = User.query.count() == 0
        hashed_password = generate_password_hash(
            form.password.data,
            method="pbkdf2:sha256",
            salt_length=16,
        )
        new_user = User(
            email=email,
            username=username,
            password=hashed_password,
            is_admin=is_first_user,
        )
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        if is_first_user:
            flash("Utworzono konto administratora (pierwszy użytkownik w systemie).")
        return redirect(url_for("main.home"))

    return render_template("register.html", form=form)


@main.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("main.index"))


# ───────────────────────── WORKSPACE / CHAT ─────────────────────────


@main.route("/home")
@login_required
def home():
    accessible_channels = get_accessible_channels(current_user)
    channel_id = request.args.get("channel_id", type=int)
    current_channel = None
    messages = []

    if channel_id is not None:
        candidate = db.session.get(Channel, channel_id)
        if not candidate or not user_has_channel_access(current_user, candidate):
            flash("Nie masz dostępu do tego kanału.")
            return redirect(url_for("main.home"))
        current_channel = candidate
        messages = (
            Message.query.filter_by(channel_id=current_channel.id)
            .options(joinedload(Message.user))
            .order_by(Message.created_at.asc())
            .all()
        )
    elif accessible_channels:
        current_channel = accessible_channels[0]
        messages = (
            Message.query.filter_by(channel_id=current_channel.id)
            .options(joinedload(Message.user))
            .order_by(Message.created_at.asc())
            .all()
        )

    return render_template(
        "home.html",
        all_channels=accessible_channels,
        current_channel=current_channel,
        messages=messages,
    )


# ───────────────────────── SOCKET.IO EVENTS ─────────────────────────


def register_socketio_events(sio):
    """Bind Socket.IO handlers cleanly on each app factory initialization."""

    @sio.on("join_room")
    def handle_join(data):
        if not current_user.is_authenticated:
            emit("error", {"error": "Wymagane logowanie."})
            return

        try:
            channel_id = int(data.get("room"))
        except (TypeError, ValueError):
            emit("error", {"error": "Nieprawidłowe ID kanału."})
            return

        channel = db.session.get(Channel, channel_id)
        if not user_has_channel_access(current_user, channel):
            emit("error", {"error": "Brak dostępu do kanału."})
            return

        join_room(str(channel.id))

    @sio.on("leave_room")
    def handle_leave(data):
        if not current_user.is_authenticated:
            return
        room = data.get("room")
        if room is not None:
            leave_room(str(room))

    @sio.on("send_message")
    def handle_message(data):
        if not current_user.is_authenticated:
            emit("error", {"error": "Musisz być zalogowany, aby wysyłać wiadomości."})
            return

        try:
            channel_id = int(data.get("room"))
        except (TypeError, ValueError):
            emit("error", {"error": "Nieprawidłowy kanał."})
            return

        content = (data.get("msg") or "").strip()
        if not content:
            emit("error", {"error": "Wiadomość nie może być pusta."})
            return
        if len(content) > 4000:
            emit("error", {"error": "Wiadomość przekracza limit 4000 znaków."})
            return

        channel = db.session.get(Channel, channel_id)
        if not user_has_channel_access(current_user, channel):
            emit("error", {"error": "Brak dostępu do tego kanału."})
            return

        # Always bind message author to authenticated current_user (never trust client username)
        message = Message(content=content, user=current_user, channel=channel)
        db.session.add(message)
        db.session.commit()

        emit(
            "message",
            {
                "id": message.id,
                "user_id": current_user.id,
                "username": current_user.username,
                "msg": message.content,
                "created_at": message.created_at.strftime("%H:%M"),
            },
            room=str(channel.id),
        )

    @sio.on("edit_message")
    def handle_edit_message(data):
        if not current_user.is_authenticated:
            emit("error", {"error": "Wymagane logowanie."})
            return

        message_id = data.get("message_id")
        new_content = (data.get("new_content") or "").strip()
        if not new_content or len(new_content) > 4000:
            emit("error", {"error": "Nieprawidłowa treść wiadomości."})
            return

        message = db.session.get(Message, message_id)
        if not message or (message.user_id != current_user.id and not current_user.is_admin):
            emit("error", {"error": "Brak uprawnień lub wiadomość nie istnieje."})
            return

        message.content = new_content
        db.session.commit()
        emit(
            "message_edited",
            {"message_id": message.id, "new_content": message.content},
            room=str(message.channel_id),
        )

    @sio.on("delete_message")
    def handle_delete_message(data):
        if not current_user.is_authenticated:
            emit("error", {"error": "Wymagane logowanie."})
            return

        message = db.session.get(Message, data.get("message_id"))
        if not message or (message.user_id != current_user.id and not current_user.is_admin):
            emit("error", {"error": "Brak uprawnień lub wiadomość nie istnieje."})
            return

        channel_id = str(message.channel_id)
        msg_id = message.id
        db.session.delete(message)
        db.session.commit()
        emit("message_deleted", {"message_id": msg_id}, room=channel_id)

    @sio.on("get_channel_users")
    def handle_get_channel_users(data):
        if not current_user.is_authenticated:
            emit("error", {"message": "Wymagane logowanie."})
            return

        try:
            channel_id = int(data.get("room"))
        except (TypeError, ValueError):
            emit("error", {"message": "Nieprawidłowe ID kanału."})
            return

        channel = db.session.get(Channel, channel_id)
        if not user_has_channel_access(current_user, channel):
            emit("error", {"message": "Brak dostępu do kanału."})
            return

        users = get_users_in_channel(channel.id)
        emit("channel_users", {"users": [serialize_user(u) for u in users]})

    @sio.on("add_user_to_channel")
    def handle_add_user_to_channel(data):
        if not current_user.is_authenticated or not current_user.is_admin:
            emit("error", {"message": "Tylko administrator może zarządzać członkami kanału."})
            return

        try:
            channel_id = int(data.get("room"))
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            emit("error", {"message": "Nieprawidłowe dane wejściowe."})
            return

        channel = db.session.get(Channel, channel_id)
        user = db.session.get(User, user_id)
        if not channel or not user:
            emit("error", {"message": "Nie znaleziono kanału lub użytkownika."})
            return

        task = channel.tasks[0] if channel.tasks else None
        if not task:
            emit("error", {"message": "Brak zadania powiązanego z tym kanałem."})
            return

        if user in task.assigned_users:
            emit("error", {"message": "Użytkownik ma już dostęp do tego kanału."})
            return

        task.assigned_users.append(user)
        db.session.commit()
        emit(
            "user_added_to_channel",
            {"user_id": user.id, "username": user.username},
            room=str(channel.id),
        )

    @sio.on("remove_user_from_channel")
    def handle_remove_user_from_channel(data):
        if not current_user.is_authenticated or not current_user.is_admin:
            emit("error", {"message": "Tylko administrator może usuwać członków kanału."})
            return

        try:
            channel_id = int(data.get("channel_id"))
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            emit("error", {"message": "Nieprawidłowe dane wejściowe."})
            return

        channel = db.session.get(Channel, channel_id)
        user = db.session.get(User, user_id)
        if not channel or not user:
            emit("error", {"message": "Nie znaleziono kanału lub użytkownika."})
            return

        removed = False
        for task in channel.tasks:
            if user in task.assigned_users:
                task.assigned_users.remove(user)
                removed = True

        if not removed:
            emit("error", {"message": "Użytkownik nie jest przypisany do tego kanału."})
            return

        db.session.commit()
        emit(
            "user_removed_from_channel",
            {"user_id": user.id, "username": user.username},
            room=str(channel.id),
        )


# ───────────────────────── MESSAGE HTTP ACTIONS ─────────────────────────


@main.route("/edit_message/<int:message_id>", methods=["POST"])
@login_required
def edit_message(message_id):
    data = request.get_json(silent=True) or {}
    new_content = (data.get("content") or "").strip()

    message = db.session.get(Message, message_id)
    if not message:
        return jsonify({"success": False, "error": "Nie znaleziono wiadomości."}), 404

    if message.user_id != current_user.id and not current_user.is_admin:
        return jsonify({"success": False, "error": "Możesz edytować tylko własne wiadomości."}), 403

    if not new_content or len(new_content) > 4000:
        return jsonify({"success": False, "error": "Treść wiadomości jest pusta lub zbyt długa."}), 400

    message.content = new_content
    db.session.commit()

    if message.channel_id:
        socketio.emit(
            "message_edited",
            {"message_id": message.id, "new_content": message.content},
            room=str(message.channel_id),
        )
    return jsonify({"success": True, "content": message.content})


@main.route("/delete_message/<int:message_id>", methods=["POST"])
@login_required
def delete_message(message_id):
    message = db.session.get(Message, message_id)
    if not message:
        return jsonify({"success": False, "error": "Nie znaleziono wiadomości."}), 404

    if message.user_id != current_user.id and not current_user.is_admin:
        return jsonify({"success": False, "error": "Możesz usuwać tylko własne wiadomości."}), 403

    channel_id = message.channel_id
    db.session.delete(message)
    db.session.commit()

    if channel_id:
        socketio.emit("message_deleted", {"message_id": message_id}, room=str(channel_id))
    return jsonify({"success": True})


@main.route("/get_registered_users", methods=["GET"])
@admin_required
def get_registered_users():
    users = User.query.order_by(User.username.asc()).all()
    return jsonify({"users": [serialize_user(u) for u in users]})


# ───────────────────────── TASKS & CHECKLISTS ─────────────────────────


@main.route("/task/<int:task_id>", methods=["GET", "POST"])
@login_required
def view_task(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        abort(404)
    if not user_has_channel_access(current_user, task.channel):
        flash("Nie masz dostępu do tego zadania.")
        return redirect(url_for("main.home"))

    form = MessageForm()
    if form.validate_on_submit():
        msg = Message(
            content=form.content.data.strip(),
            user_id=current_user.id,
            task_id=task.id,
            channel_id=task.channel_id,
        )
        db.session.add(msg)
        db.session.commit()
        return redirect(url_for("main.view_task", task_id=task.id))

    task_messages = (
        Message.query.filter_by(task_id=task.id)
        .options(joinedload(Message.user))
        .order_by(Message.created_at.asc())
        .all()
    )
    return render_template("view_task.html", task=task, messages=task_messages, form=form)


@main.route("/add_task", methods=["GET", "POST"])
@admin_required
def add_task():
    form = AddTaskForm()
    users = User.query.order_by(User.username.asc()).all()
    form.users.choices = [(user.id, user.username) for user in users]

    if form.validate_on_submit():
        channel_id = create_unique_channel(form.title.data)
        task = Task(
            title=form.title.data.strip(),
            description=form.description.data.strip(),
            channel_id=channel_id,
        )

        # Collect checklist items in order while filtering empty entries
        checklist_keys = sorted(
            [k for k in request.form.keys() if k.startswith("checklist-")],
            key=lambda k: int(k.split("-")[1]) if k.split("-")[1].isdigit() else 9999,
        )
        for key in checklist_keys:
            desc = request.form[key].strip()
            if desc:
                task.checklist.append(ChecklistItem(description=desc[:255]))

        for user_id in form.users.data:
            user = db.session.get(User, user_id)
            if user:
                task.assigned_users.append(user)

        db.session.add(task)
        db.session.commit()
        flash("Zadanie oraz kanał zostały utworzone.")
        return redirect(url_for("main.home", channel_id=channel_id))

    return render_template("add_task.html", form=form)


@main.route("/delete_task/<int:channel_id>", methods=["DELETE"])
@admin_required
def delete_task(channel_id):
    channel = db.session.get(Channel, channel_id)
    if not channel:
        return jsonify({"success": False, "error": "Kanał nie istnieje."}), 404

    try:
        db.session.delete(channel)
        db.session.commit()
        return jsonify({"success": True})
    except Exception as exc:
        db.session.rollback()
        return jsonify({"success": False, "error": str(exc)}), 500


@main.route("/get_channel_tasks/<int:channel_id>", methods=["GET"])
@login_required
def get_channel_tasks(channel_id):
    channel = db.session.get(Channel, channel_id)
    if not channel:
        return jsonify({"message": "Channel not found"}), 404
    if not user_has_channel_access(current_user, channel):
        return jsonify({"message": "Permission denied"}), 403

    serialized_tasks = []
    for task in channel.tasks:
        serialized_tasks.append(
            {
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "checklist": [
                    {
                        "id": item.id,
                        "description": item.description,
                        "is_completed": item.is_completed,
                        "completed_by": item.completed_by.username if item.completed_by else None,
                    }
                    for item in task.checklist
                ],
            }
        )
    return jsonify({"tasks": serialized_tasks})


@main.route("/complete_checklist_item/<int:item_id>", methods=["POST"])
@login_required
def complete_checklist_item(item_id):
    item = db.session.get(ChecklistItem, item_id)
    if not item:
        return jsonify({"success": False, "message": "Element checklisty nie istnieje."}), 404
    if not user_has_channel_access(current_user, item.task.channel):
        return jsonify({"success": False, "message": "Brak dostępu do tego kanału."}), 403

    if item.is_completed:
        item.is_completed = False
        item.completed_by_id = None
        item.completed_at = None
        status = "reopened"
    else:
        item.is_completed = True
        item.completed_by_id = current_user.id
        item.completed_at = utcnow()
        status = "completed"

    db.session.commit()
    return jsonify({"success": True, "status": status, "is_completed": item.is_completed})


@main.route("/add_checklist_item", methods=["POST"])
@admin_required
def add_checklist_item():
    data = request.get_json(silent=True) or {}
    task_id = data.get("task_id")
    description = (data.get("description") or "").strip()

    if not task_id or not description:
        return jsonify({"success": False, "error": "Wymagane ID zadania oraz treść elementu."}), 400

    task = db.session.get(Task, task_id)
    if not task:
        return jsonify({"success": False, "error": "Nie znaleziono zadania."}), 404

    checklist_item = ChecklistItem(description=description[:255], task=task)
    db.session.add(checklist_item)
    db.session.commit()
    return jsonify(
        {
            "success": True,
            "item_id": checklist_item.id,
            "description": checklist_item.description,
        }
    )


@main.route("/delete_checklist_item/<int:item_id>", methods=["DELETE"])
@admin_required
def delete_checklist_item(item_id):
    checklist_item = db.session.get(ChecklistItem, item_id)
    if not checklist_item:
        return jsonify({"success": False, "error": "Nie znaleziono elementu."}), 404

    db.session.delete(checklist_item)
    db.session.commit()
    return jsonify({"success": True, "message": "Element checklisty został usunięty."})


# ───────────────────────── ANALYTICS & REPORTS ─────────────────────────


@main.route("/analytics")
@login_required
def analytics_dashboard():
    days = request.args.get("days", default=30, type=int)
    days = days if days in (7, 14, 30, 90) else 30
    overview = get_team_overview(days=days)
    return render_template("analytics.html", overview=overview, selected_days=days)


@main.route("/analytics/export/csv")
@login_required
def export_csv():
    days = request.args.get("days", default=30, type=int)
    payload = export_analytics_csv(days=days)
    filename = f"teamops_analytics_{utcnow().strftime('%Y%m%d')}.csv"
    return Response(
        payload,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@main.route("/analytics/export/xlsx")
@login_required
def export_xlsx():
    days = request.args.get("days", default=30, type=int)
    payload = export_analytics_excel(days=days)
    filename = f"teamops_analytics_{utcnow().strftime('%Y%m%d')}.xlsx"
    return Response(
        payload,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@main.route("/checklist_report/<int:year>/<int:month>", methods=["GET"])
@login_required
def checklist_report(year, month):
    try:
        report_data = get_monthly_checklist_report(year, month)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"year": year, "month": month, "checklist_report": report_data})


@main.route("/user_report/<int:user_id>", methods=["GET"])
@login_required
def user_report(user_id):
    if not current_user.is_admin and current_user.id != user_id:
        flash("Możesz przeglądać tylko własny raport produktywności.")
        return redirect(url_for("main.home"))

    user = db.session.get(User, user_id)
    if not user:
        flash("Nie znaleziono użytkownika.")
        return redirect(url_for("main.home"))

    year = request.args.get("year", default=utcnow().year, type=int)
    start_date = datetime(year, 1, 1)
    end_date = datetime(year + 1, 1, 1)

    completed_items = (
        ChecklistItem.query.filter(
            ChecklistItem.completed_by_id == user.id,
            ChecklistItem.is_completed.is_(True),
            ChecklistItem.completed_at >= start_date,
            ChecklistItem.completed_at < end_date,
        )
        .order_by(ChecklistItem.completed_at.desc())
        .all()
    )

    msg_count = Message.query.filter(
        Message.user_id == user.id,
        Message.created_at >= start_date,
        Message.created_at < end_date,
    ).count()

    report_data = [
        {
            "task_id": item.task_id,
            "task_title": item.task.title if item.task else "-",
            "channel_name": item.task.channel.name if item.task and item.task.channel else "-",
            "description": item.description,
            "completed_at": item.completed_at.strftime("%Y-%m-%d %H:%M"),
        }
        for item in completed_items
    ]
    return render_template(
        "user_report.html",
        user=user,
        report_data=report_data,
        selected_year=year,
        msg_count=msg_count,
    )


# ───────────────────────── REST API v1 ─────────────────────────


@main.route("/api/v1/health", methods=["GET"])
def api_health():
    return jsonify(
        {
            "status": "ok",
            "service": "TeamOps Communicator",
            "version": "2.0.0",
            "timestamp": utcnow().isoformat() + "Z",
        }
    )


@main.route("/api/v1/analytics/overview", methods=["GET"])
@login_required
def api_analytics_overview():
    days = request.args.get("days", default=30, type=int)
    return jsonify(get_team_overview(days=days))


@main.route("/api/v1/reports/monthly/<int:year>/<int:month>", methods=["GET"])
@login_required
def api_monthly_report(year, month):
    try:
        data = get_monthly_checklist_report(year, month)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"year": year, "month": month, "users": data})


# ───────────────────────── ADMIN PANEL ─────────────────────────


@main.route("/admin_panel.html")
@admin_required
def admin_panel_legacy():
    return redirect(url_for("main.admin_panel"))


@main.route("/admin")
@admin_required
def admin_panel():
    all_users = User.query.order_by(User.is_admin.desc(), User.username.asc()).all()
    return render_template("admin_panel.html", all_users=all_users)


@main.route("/admin/delete_user/<int:user_id>", methods=["POST"])
@admin_required
def admin_panel_delete_user(user_id):
    if user_id == current_user.id:
        flash("Nie możesz usunąć własnego konta administratora.")
        return redirect(url_for("main.admin_panel"))

    user = db.session.get(User, user_id)
    if not user:
        flash("Nie znaleziono użytkownika.")
        return redirect(url_for("main.admin_panel"))

    try:
        db.session.delete(user)
        db.session.commit()
        flash(f"Użytkownik {user.username} został usunięty.")
    except Exception as exc:
        db.session.rollback()
        flash(f"Błąd podczas usuwania: {exc}")
    return redirect(url_for("main.admin_panel"))


@main.route("/admin/toggle_admin/<int:user_id>", methods=["POST"])
@admin_required
def admin_panel_toggle_admin(user_id):
    if user_id == current_user.id:
        flash("Nie możesz odebrać uprawnień samemu sobie.")
        return redirect(url_for("main.admin_panel"))

    user = db.session.get(User, user_id)
    if not user:
        flash("Nie znaleziono użytkownika.")
        return redirect(url_for("main.admin_panel"))

    user.is_admin = not user.is_admin
    db.session.commit()
    state = "otrzymał uprawnienia administratora" if user.is_admin else "stracił uprawnienia administratora"
    flash(f"Użytkownik {user.username} {state}.")
    return redirect(url_for("main.admin_panel"))

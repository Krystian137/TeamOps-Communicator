from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from sqlalchemy import func

from extensions import db
from models import Channel, ChecklistItem, Message, Task, User, utcnow


def get_team_overview(days: int = 30) -> dict[str, Any]:
    """Compute team productivity, task completion, and communication analytics."""
    days = max(7, min(days, 365))
    now = utcnow()
    cutoff = now - timedelta(days=days - 1)
    cutoff_day = datetime(cutoff.year, cutoff.month, cutoff.day)

    total_users = db.session.query(func.count(User.id)).scalar() or 0
    total_channels = db.session.query(func.count(Channel.id)).scalar() or 0
    total_tasks = db.session.query(func.count(Task.id)).scalar() or 0
    total_messages = db.session.query(func.count(Message.id)).scalar() or 0

    all_items = ChecklistItem.query.all()
    total_items = len(all_items)
    completed_items = [item for item in all_items if item.is_completed]
    completed_count = len(completed_items)
    completion_rate = round((completed_count / total_items) * 100, 1) if total_items else 0.0

    # Average checklist completion turnaround in hours
    turnarounds = []
    for item in completed_items:
        if item.completed_at and item.created_at and item.completed_at >= item.created_at:
            hours = (item.completed_at - item.created_at).total_seconds() / 3600.0
            turnarounds.append(hours)
    avg_completion_hours = round(sum(turnarounds) / len(turnarounds), 1) if turnarounds else 0.0

    # User leaderboard (SQL counts + turnaround metrics)
    msg_counts = dict(
        db.session.query(Message.user_id, func.count(Message.id))
        .filter(Message.user_id.isnot(None))
        .group_by(Message.user_id)
        .all()
    )
    completed_by_user: dict[int, list[ChecklistItem]] = defaultdict(list)
    for item in completed_items:
        if item.completed_by_id is not None:
            completed_by_user[item.completed_by_id].append(item)

    users = User.query.order_by(User.username.asc()).all()
    user_leaderboard = []
    for user in users:
        u_items = completed_by_user.get(user.id, [])
        u_turnarounds = [
            (it.completed_at - it.created_at).total_seconds() / 3600.0
            for it in u_items
            if it.completed_at and it.created_at and it.completed_at >= it.created_at
        ]
        u_avg_hours = round(sum(u_turnarounds) / len(u_turnarounds), 1) if u_turnarounds else 0.0
        u_msgs = msg_counts.get(user.id, 0)
        u_completed = len(u_items)
        user_leaderboard.append(
            {
                "id": user.id,
                "username": user.username,
                "is_admin": user.is_admin,
                "assigned_tasks": len(user.tasks),
                "completed_items": u_completed,
                "messages_sent": u_msgs,
                "avg_completion_hours": u_avg_hours,
                "activity_score": u_completed * 3 + u_msgs,
            }
        )
    user_leaderboard.sort(key=lambda u: (-u["completed_items"], -u["messages_sent"], u["username"]))

    # Channel progress & message activity
    channel_msg_counts = dict(
        db.session.query(Message.channel_id, func.count(Message.id))
        .filter(Message.channel_id.isnot(None))
        .group_by(Message.channel_id)
        .all()
    )
    channels = Channel.query.order_by(Channel.id.asc()).all()
    channel_progress = []
    for ch in channels:
        ch_tasks = ch.tasks
        ch_items = [it for task in ch_tasks for it in task.checklist]
        ch_done = sum(1 for it in ch_items if it.is_completed)
        ch_total = len(ch_items)
        ch_pending = ch_total - ch_done
        ch_rate = round((ch_done / ch_total) * 100, 1) if ch_total else 0.0
        channel_progress.append(
            {
                "id": ch.id,
                "name": ch.name,
                "task_count": len(ch_tasks),
                "total_items": ch_total,
                "completed_items": ch_done,
                "pending_items": ch_pending,
                "completion_rate": ch_rate,
                "message_count": channel_msg_counts.get(ch.id, 0),
            }
        )

    # Daily activity trend (zero-filled over requested window)
    daily_msgs: dict[str, int] = defaultdict(int)
    daily_done: dict[str, int] = defaultdict(int)
    hourly_msgs = [0] * 24

    recent_messages = Message.query.filter(Message.created_at >= cutoff_day).all()
    for msg in recent_messages:
        if msg.created_at:
            daily_msgs[msg.created_at.strftime("%Y-%m-%d")] += 1
            hourly_msgs[msg.created_at.hour] += 1

    for item in completed_items:
        if item.completed_at and item.completed_at >= cutoff_day:
            daily_done[item.completed_at.strftime("%Y-%m-%d")] += 1

    daily_activity = []
    for offset in range(days):
        day = cutoff_day + timedelta(days=offset)
        key = day.strftime("%Y-%m-%d")
        daily_activity.append(
            {
                "date": key,
                "label": day.strftime("%d.%m"),
                "messages": daily_msgs.get(key, 0),
                "completed_items": daily_done.get(key, 0),
            }
        )

    # Recent completed checklist log
    recent_completed = (
        ChecklistItem.query.filter(
            ChecklistItem.is_completed.is_(True),
            ChecklistItem.completed_at.isnot(None),
        )
        .order_by(ChecklistItem.completed_at.desc())
        .limit(15)
        .all()
    )
    recent_completions = [
        {
            "id": it.id,
            "task_id": it.task_id,
            "task_title": it.task.title if it.task else "-",
            "channel_name": it.task.channel.name if it.task and it.task.channel else "-",
            "description": it.description,
            "username": it.completed_by.username if it.completed_by else "Nieznany",
            "completed_at": it.completed_at.strftime("%Y-%m-%d %H:%M") if it.completed_at else "-",
        }
        for it in recent_completed
    ]

    return {
        "generated_at": now.strftime("%Y-%m-%d %H:%M UTC"),
        "window_days": days,
        "kpis": {
            "total_users": total_users,
            "total_channels": total_channels,
            "total_tasks": total_tasks,
            "total_checklist_items": total_items,
            "completed_checklist_items": completed_count,
            "pending_checklist_items": total_items - completed_count,
            "completion_rate": completion_rate,
            "total_messages": total_messages,
            "avg_completion_hours": avg_completion_hours,
        },
        "user_leaderboard": user_leaderboard,
        "channel_progress": channel_progress,
        "daily_activity": daily_activity,
        "hourly_distribution": [
            {"hour": f"{h:02d}:00", "messages": hourly_msgs[h]} for h in range(24)
        ],
        "recent_completions": recent_completions,
    }


def get_monthly_checklist_report(year: int, month: int) -> list[dict[str, Any]]:
    """Return per-user completed checklist items for a given year and month."""
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        raise ValueError("Invalid year or month.")

    start_date = datetime(year, month, 1)
    end_date = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)

    users = User.query.order_by(User.username.asc()).all()
    report_data = []
    for user in users:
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
        report_data.append(
            {
                "user_id": user.id,
                "username": user.username,
                "completed_checklist_items": len(completed_items),
                "items": [
                    {
                        "id": item.id,
                        "task_id": item.task_id,
                        "task_title": item.task.title if item.task else "-",
                        "description": item.description,
                        "completed_at": item.completed_at.strftime("%Y-%m-%d %H:%M"),
                    }
                    for item in completed_items
                ],
            }
        )
    return report_data


def export_analytics_csv(days: int = 30) -> bytes:
    """Export user productivity metrics as UTF-8 BOM CSV for direct Excel import."""
    overview = get_team_overview(days=days)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "User ID",
            "Username",
            "Role",
            "Assigned Tasks",
            "Completed Checklist Items",
            "Messages Sent",
            "Avg Completion Time (h)",
            "Activity Score",
        ]
    )
    for row in overview["user_leaderboard"]:
        writer.writerow(
            [
                row["id"],
                row["username"],
                "Admin" if row["is_admin"] else "Member",
                row["assigned_tasks"],
                row["completed_items"],
                row["messages_sent"],
                row["avg_completion_hours"],
                row["activity_score"],
            ]
        )
    return buffer.getvalue().encode("utf-8-sig")


def export_analytics_excel(days: int = 30) -> bytes:
    """Export styled multi-sheet Excel (.xlsx) workbook with team KPIs and logs."""
    overview = get_team_overview(days=days)
    wb = Workbook()

    header_fill = PatternFill(start_color="111720", end_color="111720", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="2DD4BF")
    body_font = Font(name="Calibri", size=10, color="1F2937")
    bold_font = Font(name="Calibri", size=10, bold=True, color="111827")
    thin_side = Side(style="thin", color="D1D5DB")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    def style_sheet(ws, headers: list[str], rows: list[list[Any]]):
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = cell_border
        ws.row_dimensions[1].height = 24

        for r_idx, row in enumerate(rows, start=2):
            ws.append(row)
            for c_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                cell.font = bold_font if c_idx == 1 else body_font
                cell.border = cell_border

        ws.freeze_panes = "A2"
        for col in ws.columns:
            max_len = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 4, 14), 48)

    # Sheet 1: Summary KPIs
    ws_kpi = wb.active
    ws_kpi.title = "Summary KPIs"
    kpis = overview["kpis"]
    style_sheet(
        ws_kpi,
        ["Metric", "Value"],
        [
            ["Generated At", overview["generated_at"]],
            ["Analysis Window (days)", overview["window_days"]],
            ["Total Team Members", kpis["total_users"]],
            ["Active Channels", kpis["total_channels"]],
            ["Total Tasks", kpis["total_tasks"]],
            ["Total Checklist Items", kpis["total_checklist_items"]],
            ["Completed Checklist Items", kpis["completed_checklist_items"]],
            ["Pending Checklist Items", kpis["pending_checklist_items"]],
            ["Checklist Completion Rate (%)", kpis["completion_rate"]],
            ["Total Messages", kpis["total_messages"]],
            ["Avg Checklist Turnaround (hours)", kpis["avg_completion_hours"]],
        ],
    )

    # Sheet 2: User Productivity
    ws_users = wb.create_sheet("User Productivity")
    style_sheet(
        ws_users,
        [
            "Username",
            "Role",
            "Assigned Tasks",
            "Completed Items",
            "Messages Sent",
            "Avg Turnaround (h)",
            "Activity Score",
        ],
        [
            [
                u["username"],
                "Admin" if u["is_admin"] else "Member",
                u["assigned_tasks"],
                u["completed_items"],
                u["messages_sent"],
                u["avg_completion_hours"],
                u["activity_score"],
            ]
            for u in overview["user_leaderboard"]
        ],
    )

    # Sheet 3: Channel Progress
    ws_channels = wb.create_sheet("Channel Progress")
    style_sheet(
        ws_channels,
        [
            "Channel",
            "Tasks",
            "Total Items",
            "Completed",
            "Pending",
            "Completion Rate (%)",
            "Messages",
        ],
        [
            [
                c["name"],
                c["task_count"],
                c["total_items"],
                c["completed_items"],
                c["pending_items"],
                c["completion_rate"],
                c["message_count"],
            ]
            for c in overview["channel_progress"]
        ],
    )

    # Sheet 4: Completed Items Log
    ws_log = wb.create_sheet("Completed Items Log")
    style_sheet(
        ws_log,
        ["Completed At", "User", "Channel", "Task", "Checklist Item"],
        [
            [
                it["completed_at"],
                it["username"],
                it["channel_name"],
                it["task_title"],
                it["description"],
            ]
            for it in overview["recent_completions"]
        ],
    )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

import io
from openpyxl import load_workbook

from analytics import get_team_overview
from seed_demo import seed_demo_data
from tests.conftest import login_as


def test_health_endpoint(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    assert body["service"] == "TeamOps Communicator"


def test_seed_demo_and_analytics_overview_calculations(app):
    seed_demo_data()
    overview = get_team_overview(days=30)

    kpis = overview["kpis"]
    assert kpis["total_users"] == 4
    assert kpis["total_channels"] == 3
    assert kpis["total_tasks"] == 3
    assert kpis["total_checklist_items"] == 14
    assert kpis["completed_checklist_items"] == 11
    assert kpis["completion_rate"] == 78.6
    assert kpis["total_messages"] == 11
    assert kpis["avg_completion_hours"] > 0
    assert len(overview["daily_activity"]) == 30
    assert len(overview["hourly_distribution"]) == 24


def test_analytics_dashboard_and_csv_excel_exports(app, client):
    seed_demo_data()
    login_as(client, "admin@teamops.dev", "Admin123!")

    # HTML dashboard
    r_dash = client.get("/analytics?days=30")
    assert r_dash.status_code == 200
    assert b"Dashboard produktywno" in r_dash.data

    # JSON API overview
    r_api = client.get("/api/v1/analytics/overview?days=14")
    assert r_api.status_code == 200
    api_data = r_api.get_json()
    assert api_data["window_days"] == 14
    assert len(api_data["user_leaderboard"]) == 4

    # CSV export (UTF-8 BOM)
    r_csv = client.get("/analytics/export/csv")
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.content_type
    assert r_csv.data.startswith(b"\xef\xbb\xbf")
    assert b"Krystian" in r_csv.data

    # Styled multi-sheet Excel (.xlsx) export
    r_xlsx = client.get("/analytics/export/xlsx")
    assert r_xlsx.status_code == 200
    assert "spreadsheetml" in r_xlsx.content_type
    wb = load_workbook(io.BytesIO(r_xlsx.data))
    assert wb.sheetnames == [
        "Summary KPIs",
        "User Productivity",
        "Channel Progress",
        "Completed Items Log",
    ]
    assert wb["User Productivity"].max_row == 5  # Header + 4 demo users


def test_monthly_report_api_validation(app, client):
    seed_demo_data()
    login_as(client, "admin@teamops.dev", "Admin123!")

    r_ok = client.get("/api/v1/reports/monthly/2026/12")
    assert r_ok.status_code == 200
    assert "users" in r_ok.get_json()

    r_bad = client.get("/api/v1/reports/monthly/2026/13")
    assert r_bad.status_code == 400

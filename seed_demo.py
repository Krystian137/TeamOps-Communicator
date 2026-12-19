"""
Populate TeamOps Communicator with realistic demo data for local testing & portfolio review.

Usage:
    python seed_demo.py
"""

from datetime import timedelta
from werkzeug.security import generate_password_hash

from extensions import db
from main import create_app
from models import Channel, ChecklistItem, Message, Task, User, utcnow


def seed_demo_data(reset: bool = False):
    if reset:
        db.drop_all()
        db.create_all()

    if User.query.count() > 0:
        print("Baza zawiera już dane. Uruchom z flagą --reset, aby wygenerować demo od zera.")
        return

    now = utcnow()

    def make_pw(raw: str) -> str:
        return generate_password_hash(raw, method="pbkdf2:sha256", salt_length=16)

    users_spec = [
        ("Krystian", "admin@teamops.dev", "Admin123!", True),
        ("Anna_BI", "anna@teamops.dev", "Member123!", False),
        ("Marek_Data", "marek@teamops.dev", "Member123!", False),
        ("Zofia_QA", "zofia@teamops.dev", "Member123!", False),
    ]
    users = {}
    for uname, email, pw, is_admin in users_spec:
        u = User(username=uname, email=email, password=make_pw(pw), is_admin=is_admin, created_at=now - timedelta(days=30))
        db.session.add(u)
        users[uname] = u
    db.session.flush()

    projects = [
        {
            "channel": "Channel: Q4 Sales ETL Pipeline",
            "title": "Q4 Sales ETL Pipeline",
            "desc": "Automatyczna ekstrakcja i walidacja danych sprzedażowych z ERP do hurtowni SQL.",
            "members": ["Krystian", "Anna_BI", "Marek_Data"],
            "items": [
                ("Zdefiniować schemat tabel docelowych i klucze obce", "Krystian", 18, 6),
                ("Napisać skrypt walidacji brakujących wartości (NULL / duplikaty)", "Marek_Data", 16, 12),
                ("Skonfigurować harmonogram nocny w GitHub Actions", "Krystian", 12, 4),
                ("Przygotować widoki SQL pod dashboard Tableau / Excel", "Anna_BI", 8, 9),
                ("Przeprowadzić testy obciążeniowe na próbie 100k wierszy", None, 5, None),
            ],
            "messages": [
                ("Krystian", "Wystartowaliśmy kanał pod pipeline Q4 — checklista jest już rozpisana.", 19, 9),
                ("Marek_Data", "Schemat wygląda czysto. Biorę na siebie skrypt walidacji anomalii i NULL-i.", 17, 11),
                ("Anna_BI", "Super, daj znać jak pojawią się pierwsze tabele — od razu podepnę KPI pod raport zarządu.", 14, 14),
                ("Krystian", "Harmonogram nocny przechodzi już na zielono. Został ostatni punkt z testami obciążeniowymi.", 6, 10),
                ("Marek_Data", "Odpalam benchmark dzisiaj po południu i wrzucę metryki czasu wykonania.", 2, 15),
            ],
        },
        {
            "channel": "Channel: Customer Churn Analysis",
            "title": "Customer Churn Analysis",
            "desc": "Analiza retencji kohortowej klientów oraz identyfikacja kluczowych czynników rezygnacji.",
            "members": ["Krystian", "Anna_BI", "Zofia_QA"],
            "items": [
                ("Wyeksportować kohorty aktywności za ostatnie 12 miesięcy", "Anna_BI", 15, 5),
                ("Policzyć wskaźnik retencji D30 / D90 w SQL", "Krystian", 11, 8),
                ("Zbudować wykresy trendów oraz raport Excel dla biznesu", "Anna_BI", 7, 14),
                ("Zweryfikować spójność liczb z raportem księgowym", "Zofia_QA", 4, 3),
            ],
            "messages": [
                ("Anna_BI", "Kohorty gotowe! Widać ciekawy spadek retencji w segmencie małych kont po 60 dniach.", 14, 10),
                ("Krystian", "Dodałem zapytania SQL z funkcjami okna — liczby zgadzają się co do procenta.", 10, 13),
                ("Zofia_QA", "Potwierdzam zgodność z zestawieniem miesięcznym, wszystkie punkty zamknięte!", 3, 16),
            ],
        },
        {
            "channel": "Channel: TeamOps Security & CI",
            "title": "TeamOps Security & CI",
            "desc": "Utwardzenie autoryzacji RBAC, ochrona CSRF/XSS oraz testy automatyczne pytest.",
            "members": ["Krystian", "Marek_Data", "Zofia_QA"],
            "items": [
                ("Wdrożyć kontrolę dostępu RBAC dla kanałów i endpointów admina", "Krystian", 10, 4),
                ("Dodać walidację tożsamości po stronie serwera w Socket.IO", "Krystian", 9, 5),
                ("Napisać testy integracyjne pytest dla API i eksportów", "Zofia_QA", 5, 11),
                ("Przeprowadzić audyt nagłówków bezpieczeństwa HTTP", None, 3, None),
                ("Skonfigurować produkcyjny obraz Docker + Gunicorn", None, 2, None),
            ],
            "messages": [
                ("Krystian", "Podpiąłem CSRF i twardą weryfikację current_user w zdarzeniach WebSocket.", 9, 12),
                ("Zofia_QA", "Testy pytest dla uprawnień i IDOR przechodzą 100% na zielono.", 4, 15),
                ("Marek_Data", "Świetna robota, dorzucę jeszcze sprawdzenie wydajności zapytań agregujących.", 1, 11),
            ],
        },
    ]

    for proj in projects:
        ch = Channel(name=proj["channel"], description=proj["desc"], created_at=now - timedelta(days=20))
        db.session.add(ch)
        db.session.flush()

        task = Task(
            title=proj["title"],
            description=proj["desc"],
            channel_id=ch.id,
            created_at=now - timedelta(days=20),
        )
        for member_name in proj["members"]:
            task.assigned_users.append(users[member_name])
        db.session.add(task)
        db.session.flush()

        for desc, completed_by, days_ago, turnaround_h in proj["items"]:
            created = now - timedelta(days=days_ago)
            if completed_by:
                completed_at = created + timedelta(hours=turnaround_h)
                item = ChecklistItem(
                    description=desc,
                    is_completed=True,
                    task_id=task.id,
                    completed_by_id=users[completed_by].id,
                    created_at=created,
                    completed_at=completed_at,
                )
            else:
                item = ChecklistItem(
                    description=desc,
                    is_completed=False,
                    task_id=task.id,
                    created_at=created,
                )
            db.session.add(item)

        for author, text, days_ago, hour in proj["messages"]:
            ts = (now - timedelta(days=days_ago)).replace(hour=hour, minute=15, second=0, microsecond=0)
            msg = Message(content=text, user_id=users[author].id, channel_id=ch.id, created_at=ts)
            db.session.add(msg)

    db.session.commit()
    print("Wygenerowano przykładowe dane demo TeamOps Communicator!")
    print("  Admin:  admin@teamops.dev / Admin123!")
    print("  Member: anna@teamops.dev  / Member123!")


if __name__ == "__main__":
    import sys

    app = create_app()
    with app.app_context():
        seed_demo_data(reset="--reset" in sys.argv)

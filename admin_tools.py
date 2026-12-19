"""
Local CLI admin utility for TeamOps Communicator.

Run from the project root:
    python admin_tools.py
"""

from getpass import getpass
from werkzeug.security import generate_password_hash

from extensions import db
from main import create_app
from models import User


def list_users():
    users = User.query.order_by(User.id.asc()).all()
    if not users:
        print("Brak użytkowników w bazie.")
        return

    print(f"\n{'ID':<5}{'Username':<20}{'Email':<30}{'Admin':<6}")
    print("-" * 61)
    for u in users:
        print(f"{u.id:<5}{u.username:<20}{u.email:<30}{'TAK' if u.is_admin else 'nie':<6}")
    print()


def reset_password(email: str, new_password: str):
    user = User.query.filter_by(email=email.strip().lower()).first()
    if not user:
        print(f"Nie znaleziono użytkownika z emailem: {email}")
        return

    user.password = generate_password_hash(new_password, method="pbkdf2:sha256", salt_length=16)
    db.session.commit()
    print(f"Hasło dla {user.username} ({user.email}) zostało zresetowane.")


def make_admin(email: str):
    user = User.query.filter_by(email=email.strip().lower()).first()
    if not user:
        print(f"Nie znaleziono użytkownika z emailem: {email}")
        return

    user.is_admin = True
    db.session.commit()
    print(f"{user.username} ({user.email}) ma teraz uprawnienia admina.")


def create_admin(username: str, email: str, password: str):
    norm_email = email.strip().lower()
    if User.query.filter_by(email=norm_email).first():
        print(f"Użytkownik z emailem {norm_email} już istnieje.")
        return

    hashed = generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)
    new_user = User(username=username.strip(), email=norm_email, password=hashed, is_admin=True)
    db.session.add(new_user)
    db.session.commit()
    print(f"Utworzono nowego admina: {new_user.username} ({new_user.email})")


def main():
    app = create_app()
    with app.app_context():
        while True:
            print("\n=== TeamOps Admin Tools ===")
            print("1. Pokaż wszystkich użytkowników")
            print("2. Zresetuj hasło istniejącego użytkownika")
            print("3. Nadaj komuś uprawnienia admina")
            print("4. Utwórz nowe konto admina")
            print("0. Wyjście")
            choice = input("Wybierz opcję: ").strip()

            if choice == "1":
                list_users()
            elif choice == "2":
                email = input("Email użytkownika: ").strip()
                new_password = getpass("Nowe hasło: ").strip()
                reset_password(email, new_password)
            elif choice == "3":
                email = input("Email użytkownika: ").strip()
                make_admin(email)
            elif choice == "4":
                username = input("Username: ").strip()
                email = input("Email: ").strip()
                password = getpass("Hasło: ").strip()
                create_admin(username, email, password)
            elif choice == "0":
                break
            else:
                print("Nieznana opcja.")


if __name__ == "__main__":
    main()

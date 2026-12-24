"""Command-line tools:

    python manage.py init                 create or upgrade the database
    python manage.py create-admin         add a Super Admin (asks for a password)
    python manage.py demo-bookings [N]    N simulated bookings, for demonstrations
    python manage.py webhook              receive Razorpay webhooks
    python manage.py backup               consistent copy of theatre.db
"""
import getpass
import sqlite3
import sys
import time

import config
from database import connect
from services import auth, seed
from services.errors import AppError


def main(args):
    command = args[0] if args else ""
    if command not in ("init", "create-admin", "demo-bookings", "webhook", "backup"):
        print(__doc__)
        return 1
    seed.initialise()
    if command == "init":
        print(f"Database ready: {config.DATABASE_PATH}")
        if not auth.one("SELECT 1 FROM users WHERE role_id=3"):
            print("No administrator yet. Set SUPERADMIN_* in .env or run: python manage.py create-admin")
    elif command == "create-admin":
        user = auth.register(input("Full name: "), input("Email: "), input("Mobile: "),
                             getpass.getpass("Password: "), "super_admin")
        print(f"Created Super Admin {user['email']}")
    elif command == "demo-bookings":
        print(f"Created {seed.demo_bookings(int(args[1]) if len(args) > 1 else 40)} simulated bookings")
    elif command == "webhook":
        from services import webhook_server
        webhook_server.serve()
    elif command == "backup":
        target = config.DATABASE_PATH.with_name(f"backup-{time.strftime('%Y%m%d-%H%M%S')}.db")
        source, copy = connect(), sqlite3.connect(target)
        source.backup(copy)
        copy.close()
        source.close()
        print(f"Saved {target}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except AppError as error:
        sys.exit(f"Error: {error}")

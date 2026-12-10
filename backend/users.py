"""Manage RAGnite accounts from the terminal.

Run these from the RAGnite folder (with the venv active):

  python -m backend.users add "ADTU/0/2023-27/BCSI/038" --name "Sofiqul Islam" --role admin
  python -m backend.users add "FAC001" --name "Dr. Deepjyoti Roy" --role faculty
  python -m backend.users import students.csv      (columns: user_id,name,role,password,programme)
  python -m backend.users list
  python -m backend.users reset "ADTU/0/2023-27/BCSI/038"
  python -m backend.users disable "ADTU/0/2023-27/BCSI/038"
  python -m backend.users enable "ADTU/0/2023-27/BCSI/038"
  python -m backend.users remove "ADTU/0/2023-27/BCSI/038"
  python -m backend.users approve "ADTU/0/2023-27/BCSI/046"   (a sign-up request)

If you leave out the password, a random one is made and printed once.
"""
import argparse
import csv
import getpass
import secrets
import sys
import time

from .auth import ROLES, hash_password, load_users, normalise_id, save_users


def new_password():
    return secrets.token_urlsafe(6)


def add_user(users, user_id, name, role, password=None, programme=""):
    uid = normalise_id(user_id)
    if not uid:
        raise ValueError("empty user ID")
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    made_up = not password
    password = password or new_password()
    users[uid] = {
        "name": name or uid,
        "programme": programme or "",
        "role": role,
        "password": hash_password(password),
        "active": True,
        "must_change": made_up,   # a printed random password must be changed on first login
        "created": time.strftime("%Y-%m-%d %H:%M"),
    }
    return uid, password, made_up


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m backend.users", description="Manage RAGnite accounts")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="add or replace one account")
    a.add_argument("user_id")
    a.add_argument("--name", default="")
    a.add_argument("--role", default="student", choices=ROLES)
    a.add_argument("--password", default=None, help="leave out to type it, or use --random")
    a.add_argument("--random", action="store_true", help="make a random password")
    a.add_argument("--programme", default="", help='e.g. "B.Tech CSE" or, for faculty, the department')

    i = sub.add_parser("import", help="add many accounts from a CSV file")
    i.add_argument("csv_file")

    sub.add_parser("list", help="show all accounts")
    for name in ("reset", "remove", "disable", "enable", "approve"):
        sub.add_parser(name).add_argument("user_id")

    args = p.parse_args(argv)
    users = load_users()

    if args.cmd == "add":
        password = args.password
        if not password and not args.random:
            password = getpass.getpass("Password (leave empty for a random one): ").strip() or None
        uid, pw, made_up = add_user(users, args.user_id, args.name, args.role, password, args.programme)
        save_users(users)
        print(f"Saved {uid} ({args.role}).")
        if made_up:
            print(f"Password: {pw}   <- give this to the user; they must change it after logging in.")

    elif args.cmd == "import":
        out_name = args.csv_file.rsplit(".", 1)[0] + "_passwords.csv"
        made = []
        with open(args.csv_file, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                if not row.get("user_id"):
                    continue
                uid, pw, made_up = add_user(users, row["user_id"], row.get("name", ""),
                                            row.get("role") or "student", row.get("password") or None,
                                            row.get("programme", ""))
                made.append((uid, row.get("name", ""), pw if made_up else "(as in your file)"))
        save_users(users)
        with open(out_name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["user_id", "name", "password"])
            w.writerows(made)
        print(f"Imported {len(made)} account(s). Passwords written to {out_name}")
        print("Hand those out privately, then delete that file.")

    elif args.cmd == "list":
        if not users:
            print("No accounts yet. Add one with: python -m backend.users add <ID> --name <NAME> --role admin")
        for uid, u in sorted(users.items()):
            state = u.get("status", "active")
            if state == "active" and not u.get("active", True):
                state = "DISABLED"
            print(f"{uid:32} {u.get('role', ''):8} {state:9} {u.get('name', '')}  (last login: {u.get('last_login', 'never')})")

    else:
        uid = normalise_id(args.user_id)
        if uid not in users:
            sys.exit(f"No account called {uid}")
        if args.cmd == "remove":
            del users[uid]
            print(f"Removed {uid}")
        elif args.cmd == "reset":
            pw = new_password()
            users[uid]["password"] = hash_password(pw)
            users[uid]["must_change"] = True
            print(f"New password for {uid}: {pw}")
        elif args.cmd == "approve":
            users[uid]["status"] = "active"
            users[uid]["active"] = True
            print(f"Approved {uid}")
        else:
            users[uid]["active"] = args.cmd == "enable"
            print(f"{uid} is now {'active' if users[uid]['active'] else 'disabled'}")
        save_users(users)


if __name__ == "__main__":
    main()

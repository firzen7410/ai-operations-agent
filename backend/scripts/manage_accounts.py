import argparse
from getpass import getuser

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.db import build_engine
from backend.app.models import Account
from backend.app.schemas.common import MAX_INT
from backend.app.services import account_access as access


def account_id_arg(value: str) -> int:
    try:
        account_id = int(value)
    except ValueError:
        account_id = 0
    if not 1 <= account_id <= MAX_INT:
        raise argparse.ArgumentTypeError(f"Account ID must be between 1 and {MAX_INT}.")
    return account_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage accounts from a trusted deployment shell.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-dev-account", help="Create a customer account for local testing.")
    issue = commands.add_parser("issue-dev-code", help="Issue a short-lived local login code.")
    issue.add_argument("account_id", type=account_id_arg)
    grant = commands.add_parser("grant-admin", help="Grant administrator access to a specific account.")
    grant.add_argument("account_id", type=account_id_arg)
    args = parser.parse_args()

    settings = Settings()
    if args.command != "grant-admin" and not settings.dev_login_enabled:
        parser.error("Development account commands require DEV_LOGIN_ENABLED=true.")

    engine = build_engine(settings.database_url)
    try:
        with Session(engine, expire_on_commit=False) as session, session.begin():
            if args.command == "create-dev-account":
                account = Account()
                session.add(account)
                session.flush()
                result = f"Created customer account {account.id}."
            elif args.command == "issue-dev-code":
                account = session.get(Account, args.account_id)
                if account is None:
                    raise SystemExit("Account not found.")
                result = access.issue_dev_code(session, account)
            else:
                result = access.grant_admin(session, args.account_id, getuser()[:200])
    except SQLAlchemyError:
        raise SystemExit("Account command failed. Verify the database connection and migration.") from None
    finally:
        engine.dispose()

    if args.command == "grant-admin":
        if result == "account_not_found":
            raise SystemExit(f"Account {args.account_id} not found. Attempt recorded.")
        print(f"Account {args.account_id}: {result}. Attempt recorded.")
    else:
        print(result)


if __name__ == "__main__":
    main()

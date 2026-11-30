import sys
from datetime import timedelta
from secrets import token_urlsafe

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Account, AccountRole, AccountSession, AdminGrantAudit, DevLoginCode, utc_now
from backend.app.services import account_access as access
from backend.scripts import manage_accounts

ADMIN_READ_ROUTES = (
    "/products", "/product-categories", "/orders", "/sales/summary", "/agent/tools", "/dashboard/summary",
    "/analytics/inventory", "/anomalies", "/forecasts", "/reports",
)


def test_existing_admin_routes_reject_anonymous_and_customer(api_database, anonymous_api):
    with Session(api_database) as session, session.begin():
        customer = Account()
        session.add(customer)
        session.flush()
        assert customer.role == AccountRole.CUSTOMER
        token = access.create_session(session, customer)
    cookies = {access.SESSION_COOKIE: token}
    headers = {access.CSRF_HEADER: access.csrf_token(token)}

    for path in ADMIN_READ_ROUTES:
        assert anonymous_api("GET", path).status_code == 401
        assert anonymous_api("GET", path, cookies=cookies).status_code == 403
    assert anonymous_api("POST", "/products", cookies=cookies, headers=headers, json={}).status_code == 403
    assert anonymous_api(
        "POST", "/product-categories", cookies=cookies, headers=headers, json={"name": "Kitchen"},
    ).status_code == 403
    assert anonymous_api("GET", "/health").status_code == 200


def test_dev_login_is_local_explicit_and_single_use(api_database, anonymous_api, monkeypatch):
    with Session(api_database) as session, session.begin():
        account = Account(role=AccountRole.ADMIN)
        session.add(account)
        session.flush()
        account_id = account.id
        code = access.issue_dev_code(session, account)
    payload = {"code": code}
    assert anonymous_api("GET", "/auth/session").json() == {
        "account": None, "csrf_token": None, "dev_login_enabled": False,
    }
    assert anonymous_api("POST", "/auth/dev-login", json=payload).status_code == 404
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "true")
    assert anonymous_api("POST", "/auth/dev-login", json=payload, headers={"Host": "shop.example"}).status_code == 404
    assert anonymous_api("POST", "/auth/dev-login", json=payload, headers={"Origin": "https://elsewhere.example"}).status_code == 403
    assert anonymous_api("POST", "/auth/dev-login", content=b"{}").status_code == 415

    invalid_code = anonymous_api("POST", "/auth/dev-login", json={"code": "short-secret"})
    assert invalid_code.status_code == 422
    assert "short-secret" not in invalid_code.text
    assert anonymous_api("POST", "/auth/dev-login", json={"code": "x" * 1024}).status_code == 413

    response = anonymous_api("POST", "/auth/dev-login", json=payload, headers={"Origin": "https://localhost"})
    assert response.status_code == 200, response.text
    assert response.json()["account"] == {"id": account_id, "role": "admin"}
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"].lower()
    assert {"httponly", "secure", "samesite=lax", "max-age=28800"} <= set(cookie.split("; ")[1:])
    token = response.cookies[access.SESSION_COOKIE]
    cookies = {access.SESSION_COOKIE: token}
    assert token not in response.text
    assert anonymous_api("POST", "/auth/dev-login", json=payload).status_code == 401
    current = anonymous_api("GET", "/auth/session", cookies=cookies)
    assert current.json() == response.json()
    assert current.headers["cache-control"] == "no-store"
    assert anonymous_api("GET", "/products", cookies=cookies).status_code == 200

    product = {"sku": "AUTH", "name": "測試商品", "price": "20.00", "stock": 2}
    invalid = {"Origin": "https://elsewhere.example", access.CSRF_HEADER: "invalid"}
    valid = {access.CSRF_HEADER: response.json()["csrf_token"]}
    assert anonymous_api("POST", "/products", cookies=cookies, json=product).status_code == 403
    assert anonymous_api("POST", "/products", cookies=cookies, headers=invalid, json=product).status_code == 403
    assert anonymous_api("POST", "/products", cookies=cookies, headers=valid, json=product).status_code == 201
    assert anonymous_api("POST", "/auth/logout", cookies=cookies).status_code == 403
    assert anonymous_api("POST", "/auth/logout", cookies=cookies, headers=valid).status_code == 204
    assert anonymous_api("GET", "/products", cookies=cookies).status_code == 401

    with Session(api_database) as session:
        assert session.get(DevLoginCode, access.token_hash(code)) is None
        assert session.get(AccountSession, access.token_hash(token)) is None


def test_expired_code_and_session_are_rejected(api_database, anonymous_api, monkeypatch):
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "true")
    code, token = token_urlsafe(32), token_urlsafe(32)
    with Session(api_database) as session, session.begin():
        account = Account(role=AccountRole.ADMIN)
        session.add(account)
        session.flush()
        expired = {
            "account_id": account.id, "role": account.role, "expires_at": utc_now() - timedelta(seconds=1),
        }
        session.add(DevLoginCode(code_hash=access.token_hash(code), **expired))
        session.add(AccountSession(token_hash=access.token_hash(token), **expired))

    assert anonymous_api("POST", "/auth/dev-login", json={"code": code}).status_code == 401
    cookies = {access.SESSION_COOKIE: token}
    assert anonymous_api("GET", "/auth/session", cookies=cookies).json()["account"] is None
    assert anonymous_api("GET", "/products", cookies=cookies).status_code == 401


def test_deployment_grant_changes_only_target_and_audits_attempts(api_database, anonymous_api, monkeypatch, capsys):
    def command(*args):
        monkeypatch.setattr(sys, "argv", ["manage_accounts", *args])
        manage_accounts.main()
        return capsys.readouterr().out.strip()

    with pytest.raises(SystemExit) as error:
        command("create-dev-account")
    assert error.value.code == 2

    monkeypatch.setenv("DEV_LOGIN_ENABLED", "true")
    command("create-dev-account")
    command("create-dev-account")
    pre_grant_code = command("issue-dev-code", "1")
    initial_login = anonymous_api("POST", "/auth/dev-login", json={"code": command("issue-dev-code", "1")})
    assert initial_login.json()["account"]["role"] == "customer"
    customer_cookie = {access.SESSION_COOKIE: initial_login.cookies[access.SESSION_COOKIE]}

    monkeypatch.setattr(manage_accounts, "getuser", lambda: "test-operator")
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "false")
    assert "granted" in command("grant-admin", "1")
    assert "already_admin" in command("grant-admin", "1")
    with pytest.raises(SystemExit, match="not found"):
        command("grant-admin", "999")

    with Session(api_database) as session:
        accounts = session.scalars(select(Account).order_by(Account.id)).all()
        assert [(account.id, account.role) for account in accounts] == [(1, "admin"), (2, "customer")]
        records = session.scalars(select(AdminGrantAudit).order_by(AdminGrantAudit.id)).all()
        assert [(item.account_id, item.operator, item.result) for item in records] == [
            (1, "test-operator", "granted"),
            (1, "test-operator", "already_admin"),
            (999, "test-operator", "account_not_found"),
        ]
        assert all(item.created_at <= utc_now() for item in records)

    assert anonymous_api("GET", "/products", cookies=customer_cookie).status_code == 401
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "true")
    assert anonymous_api("POST", "/auth/dev-login", json={"code": pre_grant_code}).status_code == 401
    new_login = anonymous_api("POST", "/auth/dev-login", json={"code": command("issue-dev-code", "1")})
    assert new_login.json()["account"]["role"] == "admin"

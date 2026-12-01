import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.app.db import build_engine
from backend.app.main import app
from backend.app.models import Account, AccountRole
from backend.app.services import account_access as access
from backend.scripts.init_db import initialize_database


@pytest.fixture
def api_database(tmp_path, monkeypatch):
    database_url = URL.create("sqlite", database=str(tmp_path / "test.db")).render_as_string()
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("PRODUCT_IMAGE_DIR", str(tmp_path / "product-images"))
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "false")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    engine = build_engine(database_url)
    try:
        initialize_database(engine)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def anonymous_api(api_database):
    def send(method: str, path: str, *, cookies=None, **kwargs):
        async def request():
            async with app.router.lifespan_context(app):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="https://localhost", cookies=cookies,
                ) as client:
                    return await client.request(method, path, **kwargs)

        return asyncio.run(request())

    return send


@pytest.fixture
def request_api(api_database, anonymous_api):
    with Session(api_database) as session, session.begin():
        admin = Account(role=AccountRole.ADMIN)
        session.add(admin)
        session.flush()
        token = access.create_session(session, admin)

    def send(method: str, path: str, **kwargs):
        headers = {access.CSRF_HEADER: access.csrf_token(token), **kwargs.pop("headers", {})}
        return anonymous_api(method, path, cookies={access.SESSION_COOKIE: token}, headers=headers, **kwargs)

    return send

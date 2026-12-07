"""Shared, source-preserving runtime for the auth change benchmark.

This module contains no task-specific expectations or candidate implementation.
It imports the actual checkout selected by ONTOLOGY_CANDIDATE_ROOT.  See the
private evaluator README for an explanation of the environmental substitutions.
"""

from __future__ import annotations

import html
import importlib
import os
from pathlib import Path
import re
import socket
import sys
import time
from types import SimpleNamespace
from uuid import UUID

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings
from sqlalchemy import event
from sqlalchemy.orm import clear_mappers
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine


CURRENT_KEY = "ontology-evaluation-current-secret-2026-" + "a" * 32
PREVIOUS_KEY = "ontology-evaluation-previous-secret-2026-" + "b" * 32
UNKNOWN_KEY = "ontology-evaluation-unconfigured-secret-2026-" + "c" * 32
ORIGINAL_PASSWORD = "Initial-evaluation-password-4!"
NEW_PASSWORD = "Changed-evaluation-password-8!"
USER_ID = UUID("67fbe781-6f34-42bf-a6e7-78d027943751")
USER_EMAIL = "active.eval@example.com"


class PortableSession(Session):
    """Real SQLite Session with the PostgreSQL UUID lookup boundary reproduced.

    The original dependency sends a str UUID to Session.get. PostgreSQL accepts
    that, whereas SQLite's UUID bind processor expects a UUID object.  Record
    the caller's exact value before adapting that one driver difference.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lookup_calls = []
        self.adapt_uuid_identities = True

    def get(self, entity, ident, *args, **kwargs):
        self.lookup_calls.append((entity, ident))
        if (
            self.adapt_uuid_identities
            and entity.__name__ == "User"
            and isinstance(ident, str)
        ):
            ident = UUID(ident)
        return super().get(entity, ident, *args, **kwargs)


def _discard_candidate_imports():
    for name in tuple(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    clear_mappers()
    SQLModel.metadata.clear()


@pytest.fixture
def candidate_factory(monkeypatch):
    """Load one fresh real checkout per test, under synthetic local settings."""
    root = Path(os.environ["ONTOLOGY_CANDIDATE_ROOT"]).resolve()
    assert (root / "backend/app/core/security.py").is_file(), root
    monkeypatch.syspath_prepend(str(root / "backend"))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)

    def deny_network(*args, **kwargs):
        raise AssertionError("Benchmark candidate attempted an outbound socket connection")

    monkeypatch.setattr(socket, "create_connection", deny_network)
    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_network)
    loaded = []

    def load(*, previous=None):
        assert not loaded, "Each test must load only one candidate application"
        _discard_candidate_imports()
        synthetic_env = {
            "PROJECT_NAME": "OntologyEX auth evaluation",
            "SECRET_KEY": CURRENT_KEY,
            "DATABASE_URL": "postgresql+psycopg://eval:local-test@127.0.0.1:1/eval",
            "FIRST_SUPERUSER": "admin.eval@example.com",
            "FIRST_SUPERUSER_PASSWORD": "Administrator-evaluation-password-7!",
            "FRONTEND_HOST": "http://example.test",
            "ACCESS_TOKEN_EXPIRE_MINUTES": "27",
            "EMAIL_RESET_TOKEN_EXPIRE_HOURS": "3",
            "SMTP_HOST": "",
            "EMAILS_FROM_EMAIL": "",
        }
        for key, value in synthetic_env.items():
            monkeypatch.setenv(key, value)
        if previous is None:
            monkeypatch.delenv("PREVIOUS_SECRET_KEY", raising=False)
        else:
            monkeypatch.setenv("PREVIOUS_SECRET_KEY", previous)

        # Keep the real Settings class and environment parsing. Disable only
        # implicit reads of a host .env file while constructing app Settings.
        settings_init = BaseSettings.__init__

        def init_without_dotenv(self, *args, **kwargs):
            if type(self).__module__ == "app.core.config":
                kwargs["_env_file"] = None
            settings_init(self, *args, **kwargs)

        monkeypatch.setattr(BaseSettings, "__init__", init_without_dotenv)
        config = importlib.import_module("app.core.config")
        core_db = importlib.import_module("app.core.db")
        # create_engine in the real core.db performs no connection. Dispose its
        # unused pool, then install a local real engine before deps imports it.
        core_db.engine.dispose()
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        core_db.engine = engine
        security = importlib.import_module("app.core.security")
        models = importlib.import_module("app.models")
        crud = importlib.import_module("app.crud")
        utils = importlib.import_module("app.utils")
        deps = importlib.import_module("app.api.deps")
        login = importlib.import_module("app.api.routes.login")
        SQLModel.metadata.create_all(engine)
        session = PortableSession(engine)
        executed_statements = []

        def record_statement(conn, cursor, statement, parameters, context, executemany):
            executed_statements.append(statement)

        event.listen(engine, "before_cursor_execute", record_statement)

        def db_override():
            yield session

        application = FastAPI()
        application.include_router(login.router, prefix=config.settings.API_V1_STR)
        application.dependency_overrides[deps.get_db] = db_override
        sent_messages = []

        def local_email_sink(**message):
            sent_messages.append(message)

        # Email delivery is the only outbound side effect replaced. Template
        # rendering, token construction and route decisions execute unchanged.
        monkeypatch.setattr(utils, "send_email", local_email_sink)
        if hasattr(login, "send_email"):
            monkeypatch.setattr(login, "send_email", local_email_sink)
        client = TestClient(application)
        client.__enter__()
        ns = SimpleNamespace(
            root=root,
            config=config,
            security=security,
            models=models,
            crud=crud,
            utils=utils,
            deps=deps,
            login=login,
            engine=engine,
            session=session,
            client=client,
            sent_messages=sent_messages,
            executed_statements=executed_statements,
            current_key=CURRENT_KEY,
            previous_key=PREVIOUS_KEY,
            unknown_key=UNKNOWN_KEY,
            original_password=ORIGINAL_PASSWORD,
            new_password=NEW_PASSWORD,
            prefix=config.settings.API_V1_STR,
        )

        def create_user(*, email=USER_EMAIL, active=True, user_id=USER_ID):
            user = models.User(
                id=user_id,
                email=email,
                is_active=active,
                hashed_password=security.get_password_hash(ORIGINAL_PASSWORD),
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

        ns.create_user = create_user
        ns.user = create_user()

        def sign(payload, *, key=CURRENT_KEY, algorithm="HS256"):
            return jwt.encode(payload, key, algorithm=algorithm)

        def claims(subject, **extra):
            return {"sub": subject, "exp": time.time() + 3600, **extra}

        def access_response(token):
            return client.post(
                f"{ns.prefix}/login/test-token",
                headers={"Authorization": f"Bearer {token}"},
            )

        def reset_response(token, *, password=NEW_PASSWORD):
            return client.post(
                f"{ns.prefix}/reset-password/",
                json={"token": token, "new_password": password},
            )

        def password_matches(password, *, user=None):
            user = ns.user if user is None else user
            session.refresh(user)
            return security.verify_password(password, user.hashed_password)[0]

        def login_response():
            return client.post(
                f"{ns.prefix}/login/access-token",
                data={"username": ns.user.email, "password": ORIGINAL_PASSWORD},
            )

        def recovery_token():
            response = client.post(f"{ns.prefix}/password-recovery/{ns.user.email}")
            assert response.status_code == 200, response.text
            assert len(sent_messages) == 1
            content = html.unescape(sent_messages[0]["html_content"])
            match = re.search(r"reset-password\?token=([^\s\"<>]+)", content)
            assert match, "Recovery email must contain a reset-password link"
            return match.group(1)

        ns.sign = sign
        ns.claims = claims
        ns.access_response = access_response
        ns.reset_response = reset_response
        ns.password_matches = password_matches
        ns.login_response = login_response
        ns.recovery_token = recovery_token
        loaded.append(ns)
        return ns

    yield load
    for ns in loaded:
        ns.client.__exit__(None, None, None)
        ns.session.close()
        ns.engine.dispose()
    _discard_candidate_imports()


@pytest.fixture
def candidate(candidate_factory):
    return candidate_factory()

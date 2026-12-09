import secrets
import ssl

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import auth, database
from app.database import Base, get_session
from app.main import app
from app.models import Employee


@pytest.fixture
def client(monkeypatch):
    password = secrets.token_urlsafe(32)
    monkeypatch.setenv("EMPLOYEE_ADMIN_PASSWORD", password)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app, base_url="https://testserver", headers={"X-Employee-Request": "1"}) as test_client:
        response = test_client.post("/session", json={"password": password})
        assert response.status_code == 204
        yield test_client, factory
        test_client.delete("/session")
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/employees"), ("post", "/employees"), ("get", "/employees/1"),
    ("patch", "/employees/1"), ("delete", "/employees/1"),
])
def test_anonymous_requests_cannot_access_employee_data(method, path):
    with TestClient(app, base_url="https://testserver") as api:
        response = api.request(method, path, json={} if method in {"post", "patch"} else None)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_session_cookie_and_sign_out(monkeypatch):
    password = secrets.token_urlsafe(32)
    monkeypatch.setenv("EMPLOYEE_ADMIN_PASSWORD", password)
    with TestClient(app, base_url="https://testserver") as api:
        headers = {"X-Employee-Request": "1"}
        assert api.get("/healthz").status_code == 200
        assert api.post("/session", json={"password": password}).status_code == 403
        assert api.post("/session", json={"password": "invalid"}, headers=headers).status_code == 401
        response = api.post("/session", json={"password": password}, headers=headers)
        assert response.status_code == 204
        cookie = response.headers["set-cookie"]
        assert cookie.startswith(f"{auth.COOKIE_NAME}=")
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
        assert response.headers["cache-control"] == "no-store"
        assert api.get("/session").status_code == 204
        assert api.delete("/employees/1").status_code == 403
        assert api.delete("/session", headers=headers).status_code == 204
        assert api.get("/session", headers={"Cookie": cookie.split(";", 1)[0]}).status_code == 401


def test_crud_pagination_and_nullable_existing_rows(client):
    api, factory = client
    with factory.begin() as session:
        session.add(Employee(employee_id=3, employee_name=None, salary=None))
    for employee_id in (2, 1):
        response = api.post("/employees", json={"employee_id": employee_id, "employee_name": "Ada", "salary": 100})
        assert response.status_code == 201
    response = api.get("/employees", params={"limit": 2, "offset": 1})
    assert [employee["employee_id"] for employee in response.json()] == [2, 3]
    assert response.json()[1]["employee_name"] is None
    assert response.json()[1]["salary"] is None
    assert api.get("/employees/1").json()["employee_name"] == "Ada"
    assert api.patch("/employees/1", json={"salary": 200}).json()["salary"] == 200
    assert api.delete("/employees/1").status_code == 204
    for method in ("get", "patch", "delete"):
        kwargs = {"json": {"salary": 1}} if method == "patch" else {}
        assert getattr(api, method)("/employees/1", **kwargs).status_code == 404


@pytest.mark.parametrize("changes", [
    {"employee_name": ""}, {"employee_name": "x" * 51}, {"employee_name": None},
    {"salary": -1}, {"salary": 2147483648}, {"salary": 1.5}, {"salary": True}, {"salary": None},
])
def test_write_validation(client, changes):
    api, _ = client
    assert api.patch("/employees/1", json=changes).status_code == 422
    assert api.post("/employees", json={"employee_id": 1, "employee_name": "Ada", "salary": 1, **changes}).status_code == 422


def test_employee_id_is_immutable_and_patch_requires_fields(client):
    api, _ = client
    assert api.patch("/employees/1", json={"employee_id": 2}).status_code == 422
    assert api.patch("/employees/1", json={}).status_code == 422


def test_duplicate_and_database_error_are_sanitized(client, monkeypatch):
    api, factory = client
    rollbacks = []
    original_rollback = factory.class_.rollback
    def rollback(session):
        rollbacks.append(True)
        original_rollback(session)
    monkeypatch.setattr(factory.class_, "rollback", rollback)
    def duplicate(session):
        raise IntegrityError("secret sql", {}, Exception(1062, "private database details"))
    monkeypatch.setattr(factory.class_, "commit", duplicate)
    response = api.post("/employees", json={"employee_id": 1, "employee_name": "Ada", "salary": 1})
    assert response.status_code == 409
    assert "private" not in response.text
    assert len(rollbacks) == 1
    def failure(session):
        raise OperationalError("secret sql", {}, Exception("private database details"))
    monkeypatch.setattr(factory.class_, "commit", failure)
    response = api.post("/employees", json={"employee_id": 1, "employee_name": "Ada", "salary": 1})
    assert response.status_code == 500
    assert "private" not in response.text and "secret" not in response.text
    assert len(rollbacks) == 2


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_failed_writes_roll_back(client, monkeypatch, method):
    api, factory = client
    with factory.begin() as session:
        session.add(Employee(employee_id=1, employee_name="Ada", salary=100))
    rollbacks = []
    original_rollback = factory.class_.rollback
    def rollback(session):
        rollbacks.append(True)
        original_rollback(session)
    def failure(session):
        raise OperationalError("secret sql", {}, Exception("private database details"))
    monkeypatch.setattr(factory.class_, "rollback", rollback)
    monkeypatch.setattr(factory.class_, "commit", failure)
    kwargs = {"json": {"salary": 200}} if method == "patch" else {}
    response = getattr(api, method)("/employees/1", **kwargs)
    assert response.status_code == 500
    assert "private" not in response.text and "secret" not in response.text
    assert len(rollbacks) == 1
    assert api.get("/employees/1").json()["salary"] == 100


@pytest.mark.parametrize("ca_path", [None, ssl.get_default_verify_paths().cafile])
def test_tidb_connection_uses_verified_tls_and_structured_url(monkeypatch, ca_path):
    monkeypatch.setattr(database, "load_dotenv", lambda: None)
    monkeypatch.delenv("TIDB_PORT", raising=False)
    monkeypatch.delenv("TIDB_CA_PATH", raising=False)
    if ca_path:
        monkeypatch.setenv("TIDB_CA_PATH", ca_path)
    for key, value in {"TIDB_HOST": "example.invalid", "TIDB_USER": "user", "TIDB_PASSWORD": "p@ss:/word", "TIDB_DB_NAME": "employees"}.items():
        monkeypatch.setenv(key, value)
    captured = {}
    def fake_create_engine(url, **kwargs):
        captured.update(url=url, **kwargs)
        return create_engine("sqlite://")
    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    database.get_session_factory.cache_clear()
    try:
        database.get_session_factory()
        assert captured["url"].drivername == "mysql+pymysql"
        assert captured["url"].port == 4000
        assert captured["url"].password == "p@ss:/word"
        assert captured["connect_args"]["ssl"].verify_mode == ssl.CERT_REQUIRED
        assert captured["connect_args"]["ssl"].check_hostname
        assert captured["hide_parameters"] is True
    finally:
        database.get_session_factory.cache_clear()


def test_missing_ca_file_fails_closed(monkeypatch):
    for key, value in {"TIDB_HOST": "example.invalid", "TIDB_PORT": "4000", "TIDB_USER": "user", "TIDB_PASSWORD": "password", "TIDB_DB_NAME": "employees", "TIDB_CA_PATH": "/nonexistent/ca.pem"}.items():
        monkeypatch.setenv(key, value)
    database.get_session_factory.cache_clear()
    try:
        with pytest.raises(database.DatabaseConfigurationError, match="TIDB_CA_PATH"):
            database.get_session_factory()
    finally:
        database.get_session_factory.cache_clear()


def test_missing_tidb_settings_return_service_unavailable(monkeypatch, caplog):
    monkeypatch.setattr(database, "load_dotenv", lambda: None)
    monkeypatch.delenv("TIDB_HOST", raising=False)
    database.get_session_factory.cache_clear()
    with TestClient(app) as api:
        assert api.get("/healthz").status_code == 200
        response = api.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert "TIDB_HOST" not in response.text
    assert "TIDB_HOST" in caplog.text

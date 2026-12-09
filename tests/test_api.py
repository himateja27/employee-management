import ssl

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import database
from app.database import Base, get_session
from app.main import app
from app.models import Employee


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client, factory
    app.dependency_overrides.clear()
    engine.dispose()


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


def test_cors_allows_vercel_frontend(client):
    api, _ = client
    response = api.options(
        "/employees",
        headers={
            "Origin": "https://employee-management.vercel.app",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://employee-management.vercel.app"


def test_cors_allows_configured_local_frontend(client):
    api, _ = client
    response = api.options(
        "/employees",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_tidb_connection_uses_verified_tls_and_structured_url(monkeypatch):
    for key, value in {"TIDB_HOST": "example.invalid", "TIDB_PORT": "4000", "TIDB_USER": "user", "TIDB_PASSWORD": "p@ss:/word", "TIDB_DB_NAME": "employees", "TIDB_CA_PATH": ssl.get_default_verify_paths().cafile}.items():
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
        with pytest.raises(OSError):
            database.get_session_factory()
    finally:
        database.get_session_factory.cache_clear()
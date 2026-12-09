import os
import ssl
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


class DatabaseConfigurationError(RuntimeError):
    pass


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    load_dotenv()
    required = ("TIDB_HOST", "TIDB_USER", "TIDB_PASSWORD", "TIDB_DB_NAME")
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise DatabaseConfigurationError(f"Missing database settings: {', '.join(missing)}")

    try:
        port = int(os.getenv("TIDB_PORT", "4000"))
    except ValueError:
        raise DatabaseConfigurationError("TIDB_PORT must be an integer") from None
    if not 1 <= port <= 65535:
        raise DatabaseConfigurationError("TIDB_PORT must be between 1 and 65535")

    try:
        tls = ssl.create_default_context(cafile=os.getenv("TIDB_CA_PATH") or None)
    except OSError:
        raise DatabaseConfigurationError("TIDB_CA_PATH could not be loaded") from None

    url = URL.create(
        "mysql+pymysql",
        username=os.environ["TIDB_USER"],
        password=os.environ["TIDB_PASSWORD"],
        host=os.environ["TIDB_HOST"],
        port=port,
        database=os.environ["TIDB_DB_NAME"],
    )
    engine = create_engine(
        url,
        connect_args={"ssl": tls},
        hide_parameters=True,
        pool_pre_ping=True,
    )
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_session():
    with get_session_factory()() as session:
        yield session

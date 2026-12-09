import os
import ssl
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    load_dotenv()
    url = URL.create(
        "mysql+pymysql",
        username=os.environ["TIDB_USER"],
        password=os.environ["TIDB_PASSWORD"],
        host=os.environ["TIDB_HOST"],
        port=int(os.environ["TIDB_PORT"]),
        database=os.environ["TIDB_DB_NAME"],
    )
    tls = ssl.create_default_context(cafile=os.environ["TIDB_CA_PATH"])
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
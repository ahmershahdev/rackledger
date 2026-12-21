from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from rackledger.db.models import Base


class Database:
    def __init__(self, url):
        if make_url(url).get_backend_name() not in {"sqlite", "postgresql"}:
            raise ValueError("RackLedger supports PostgreSQL and SQLite")
        self.engine = create_engine(url, pool_pre_ping=True)
        if self.engine.dialect.name == "sqlite":

            @event.listens_for(self.engine, "connect")
            def configure(connection, _):
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("PRAGMA busy_timeout=10000")

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self):
        with self.engine.begin() as connection:
            if self.engine.dialect.name == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            Base.metadata.create_all(connection)

    @contextmanager
    def transaction(self, write=False):
        with self.sessions() as session:
            if self.engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise

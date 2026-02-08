import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch
import os
import sys

TEST_DB_URL = "sqlite:///./test_dragon_core.db"
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import Base, User
from web_server import app, failed_logins

@pytest.fixture(scope="function", autouse=True)
def reset_failed_logins():
    failed_logins.clear()

@pytest.fixture(scope="session")
def engine():
    engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("./test_dragon_core.db"):
        try:
            os.remove("./test_dragon_core.db")
        except:
            pass

@pytest.fixture(scope="function")
def db_session(engine):
    connection = engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()
    yield session
    session.close()
    transaction.rollback()
    connection.close()

@pytest.fixture(scope="function")
def client(db_session):
    with patch("web_server.get_db", return_value=db_session):
        with app.test_client() as c:
            with app.app_context():
                yield c

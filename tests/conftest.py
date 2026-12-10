from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.main import create_app


@pytest.fixture(scope="session")
def application():
    settings = Settings()
    if not settings.name.endswith("_test"):
        raise RuntimeError("Integration tests require a dedicated database ending in _test")
    return create_app(settings)


@pytest.fixture(scope="session")
def client(application):
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def engine(client, application):
    engine = application.state.engine
    assert engine.dialect.name == "postgresql"
    with engine.connect() as connection:
        assert "PostgreSQL" in connection.scalar(text("SELECT version()"))
    return engine


@pytest.fixture
def user_id():
    # No truncation or database deletion: each test has independent users and payments.
    return uuid4().int % (2**63 - 1) + 1


@pytest.fixture
def fund(client, user_id):
    def topup(amount=10, *, payment_id=None, target_user=None):
        response = client.post(
            "/topup",
            json={
                "user_id": target_user or user_id,
                "payment_id": payment_id or str(uuid4()),
                "amount": amount,
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    return topup

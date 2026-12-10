import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event

from app import main
from app.core.config import Settings
from app.core.database import build_engine


@pytest.mark.parametrize("available", [True, False])
def test_lifespan_checks_database_and_disposes_pool(monkeypatch, available):
    settings = (
        Settings()
        if available
        else Settings(host="127.0.0.1", port=1, password=SecretStr("test-secret"))
    )
    engine = build_engine(settings)
    disposed = []
    event.listen(engine, "engine_disposed", lambda engine: disposed.append(True))
    monkeypatch.setattr(main, "build_engine", lambda settings: engine)
    application = main.create_app(settings)
    if available:
        with TestClient(application) as client:
            assert client.get("/health").status_code == 200
            assert application.state.engine is engine
            assert engine.pool.size() == settings.pool_size
            assert engine.pool.checkedout() == 0
    else:
        with pytest.raises(
            RuntimeError, match="Database unavailable during application startup"
        ) as error:
            with TestClient(application):
                pytest.fail("Application started without a database connection")
        assert "test-secret" not in str(error.value)
    assert disposed == [True]

import tempfile
from pathlib import Path
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.database as database_mod
import app.main as main_mod


@pytest.fixture(scope="session", autouse=True)
def isolated_test_db():
    """Run all pytest suites against an isolated temporary SQLite database."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="vajah_test_"))
    test_db_url = f"sqlite:///{(tmp_dir / 'test_vajah.db').as_posix()}"
    test_engine = create_engine(test_db_url, connect_args={"check_same_thread": False}, future=True)
    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)

    database_mod.engine = test_engine
    database_mod.SessionLocal = test_session_local
    main_mod.SessionLocal = test_session_local
    database_mod.init_db()
    yield
    test_engine.dispose()

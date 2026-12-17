from pathlib import Path
import os
import shutil
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Configure isolated test database & storage before importing app modules
TEST_RUNS_ROOT = Path(__file__).parent / ".tmp_runs"
TEST_DB_PATH = Path(__file__).parent / "test_rankwise.db"
TEST_STORAGE_DIR = Path(__file__).parent / "test_storage"

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["STORAGE_DIR"] = str(TEST_STORAGE_DIR)
os.environ["AI_ENABLED"] = "false"

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import create_app
from app.seed import seed_demo_data


@pytest.fixture()
def db_session_factory():
    run_dir = TEST_RUNS_ROOT / uuid.uuid4().hex[:10]
    run_dir.mkdir(parents=True, exist_ok=True)
    db_file = run_dir / "rankwise_test.db"
    storage_dir = run_dir / "storage"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
    os.environ["STORAGE_DIR"] = str(storage_dir)
    get_settings.cache_clear()

    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    db = TestingSessionLocal()
    try:
        seed_demo_data(db)
    finally:
        db.close()

    yield TestingSessionLocal, engine
    engine.dispose()
    shutil.rmtree(run_dir, ignore_errors=True)


@pytest.fixture()
def client(db_session_factory):
    TestingSessionLocal, _ = db_session_factory
    app = create_app()

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c

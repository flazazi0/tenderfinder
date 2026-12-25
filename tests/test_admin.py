import hashlib
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

import tf_admin
import tf_store

APP = Path(__file__).resolve().parents[1] / "app.py"
TEST_KEY = "test key for isolated runs only"


def admin():
    app = AppTest.from_file(str(APP), default_timeout=12)
    app.query_params["analytics"] = "1"
    app.run()
    assert not app.exception
    return app


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("TF_OWNER_SHA256", hashlib.sha256(TEST_KEY.encode()).hexdigest())
    monkeypatch.setenv("TF_ANALYTICS_DATABASE_URL", "")
    monkeypatch.setattr(tf_store, "LOCAL_DB", tmp_path / "test.sqlite3")


def login(app, key=TEST_KEY):
    app.text_input[0].set_value(key)
    app.button[0].click().run()
    assert not app.exception
    return app


def test_reject_wrong_key_before_reading(monkeypatch):
    read = Mock()
    monkeypatch.setattr(tf_store, "read_events", read)
    app = login(admin(), "incorrect")
    assert app.error and not app.dataframe
    assert not app.text_input[0].value
    read.assert_not_called()


def test_auth_is_session_only_and_logout_clears_data():
    app = login(admin())
    assert len(app.code) == 4
    assert not admin().code
    next(b for b in app.button if b.label == "Sign out").click().run()
    assert app.text_input and not app.code


def test_expiration_and_rotation(monkeypatch):
    app = login(admin())
    app.session_state["_tf_auth"] = (0, tf_admin._verifier())
    app.run()
    assert app.text_input and not app.code
    login(app)
    monkeypatch.setenv("TF_OWNER_SHA256", "")
    app.run()
    assert app.text_input and not app.code


def test_public_visit_to_private_dashboard(monkeypatch, tmp_path):
    import json
    from datetime import datetime, timezone
    monkeypatch.chdir(tmp_path)
    Path("data").mkdir()
    Path("data/matches.json").write_text(json.dumps({
        "updated": datetime.now(timezone.utc).isoformat(), "tenders": []
    }))
    visitor = AppTest.from_file(str(APP))
    visitor.query_params["ref"] = "cv"
    visitor.run()
    assert not tf_store.LOCAL_DB.exists()
    next(b for b in visitor.button if b.label == "Allow").click().run()
    visitor.text_input[0].set_value("a private query").run()
    app = login(admin())
    assert app.metric[0].value == "1"
    events, _ = tf_store.read_events()
    assert [e["kind"] for e in events] == ["visit", "search"]
    assert events[0]["source"] == "cv" and "private query" not in str(events)
    next(b for b in visitor.button if b.label == "Stop and delete this visit").click().run()
    app.run()
    assert not app.exception and app.metric[0].value == "0"
    assert tf_store.read_events()[0] == []

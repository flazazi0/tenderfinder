"""Exercise the actual visitor app with isolated, synthetic records."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import pytest
from streamlit.testing.v1 import AppTest

from tf_events import referral

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def visitor(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc)
    row = dict(
        title="Community centre", buyer="Example council", region="South West",
        value=None, first_seen=now.date().isoformat(), summary="", why="Feasibility",
        deadline=(now + timedelta(days=10)).isoformat(),
        link="https://www.find-tender.service.gov.uk/Notice/012345-2026",
    )
    monkeypatch.chdir(tmp_path)
    Path("data").mkdir()
    Path("data/matches.json").write_text(json.dumps(dict(updated=now.isoformat(), tenders=[row])))
    store, geo = Mock(), Mock()
    store.record.return_value = store.forget.return_value = True
    geo.describe.return_value = dict(
        country="GB", city="London", lat=51.5, lon=-0.1,
        network="Example network", browser="Firefox", os="Linux",
    )
    monkeypatch.setitem(sys.modules, "tf_store", store)
    monkeypatch.setitem(sys.modules, "tf_geo", geo)
    app = AppTest.from_file(str(APP))
    app.query_params["ref"] = "Revera"
    app.run()
    assert not app.exception
    return app, store, geo


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def kinds(store):
    return [call.args[1] for call in store.record.call_args_list]


def test_referrals_use_only_known_labels():
    assert referral(None) == referral("") == "direct"
    assert referral(" CV ") == "cv"
    assert referral("name@example.org") == "other"


def test_no_collection_by_default_or_after_decline(visitor):
    app, store, geo = visitor
    app.download_button[0].click().run()
    click(app, "Decline")
    app.text_input[0].set_value("private").run()
    assert not app.exception
    assert not store.mock_calls and not geo.mock_calls


def test_record_explicit_interactions_once_without_search_or_filter_values(visitor):
    app, store, geo = visitor
    click(app, "Allow")
    app.run()
    app.text_input[0].set_value("private term").run()
    app.text_input[0].set_value("").run()
    app.multiselect[0].select("South West").run()
    app.segmented_control[0].set_value("All open").run()
    app.download_button[0].click().run()
    app.run()
    assert not app.exception
    assert kinds(store) == ["visit", "search", "region", "filter", "download"]
    visit = store.record.call_args_list[0].args[0]
    assert visit["source"] == "revera" and UUID(visit["id"]).version == 4
    assert all(c.args == (visit, c.args[1], None) for c in store.record.call_args_list)
    assert "private term" not in str(store.mock_calls)
    assert "South West" not in str(store.mock_calls)
    geo.describe.assert_called_once()


def test_tender_views_are_opens_only(visitor):
    app, store, _ = visitor
    click(app, "Allow")
    # Streamlit's AppTest has no click API for expanders or link buttons.
    # Simulate the boolean state and link trigger sent by the frontend.
    for expanded in (True, True, False):
        states = app._tree.get_widget_states()
        states.widgets.add(id=app.expander[0].proto.id, bool_value=expanded)
        app._run(states)
    states = app._tree.get_widget_states()
    states.widgets.add(id=app.link_button[0].proto.id, trigger_value=True)
    app._run(states)
    app.run()
    assert not app.exception
    assert kinds(store) == ["visit", "details", "open"]
    assert store.record.call_args.args[2]["link"] == app.link_button[0].proto.url


def test_withdrawal_stops_immediately_and_retries_deletion(visitor):
    app, store, _ = visitor
    click(app, "Allow")
    original = store.record.call_args.args[0]["id"]
    store.forget.side_effect = [RuntimeError("private failure"), True]
    click(app, "Stop and delete this visit")
    app.download_button[0].click().run()
    assert "private failure" not in str(app.warning)
    assert kinds(store) == ["visit"]
    click(app, "Retry deletion")
    assert [c.args for c in store.forget.call_args_list] == [(original,), (original,)]
    click(app, "Allow for this visit")
    assert store.record.call_args.args[0]["id"] != original


def test_unavailable_analytics_does_not_break_tender_finder(visitor):
    app, store, geo = visitor
    geo.describe.side_effect = RuntimeError("private lookup error")
    store.record.side_effect = RuntimeError("private store error")
    click(app, "Allow")
    assert not app.download_button[0].disabled
    assert any("Analytics unavailable" in c.value for c in app.caption)
    app.download_button[0].click().run()
    assert not app.exception
    assert kinds(store) == ["visit"]

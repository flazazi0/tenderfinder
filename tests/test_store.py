from concurrent.futures import ThreadPoolExecutor
import sqlite3
from uuid import uuid4

import pytest

import tf_store as store


@pytest.fixture(autouse=True)
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "LOCAL_DB", tmp_path / "private" / "test.sqlite3")
    monkeypatch.setenv("TF_ANALYTICS_DATABASE_URL", "")


def visit():
    return dict(id=uuid4().hex, source="linkedin", city="London", country="United Kingdom",
                lat=51.5, lon=-0.1, network="Test network", browser="Chrome", os="Linux")


def test_persist_only_explicit_fields():
    v = dict(visit(), ip="192.0.2.142", user_agent="discard", source="discard")
    tender = {"link": "https://www.find-tender.service.gov.uk/Notice/012345-2026",
              "title": "A council's tender", "summary": "discard"}
    assert store.record(v, "visit")
    assert store.record(v, "open", tender)
    assert store.record(v, "search", tender)
    assert not store.record(v, "details", dict(tender, link="https://example.org"))
    assert not store.record(v, "not-an-event")
    events, persistent = store.read_events()
    assert not persistent and len(events) == 3
    assert "discard" not in str(events) and v["ip"] not in str(events)
    assert all(e["source"] == "other" for e in events)
    assert next(e["title"] for e in events if e["kind"] == "open") == tender["title"]
    assert not next(e["link"] for e in events if e["kind"] == "search")


def test_forget_cascades_and_late_actions_are_ignored():
    v1, v2 = visit(), visit()
    for v in (v1, v2):
        store.record(v, "visit")
        store.record(v, "download")
    assert store.forget(v1["id"])
    assert store.forget(v1["id"])
    assert not store.record(v1, "filter")
    assert {e["id"] for e in store.read_events()[0]} == {v2["id"]}
    with sqlite3.connect(store.LOCAL_DB) as db:
        assert db.execute("SELECT visit_id FROM actions").fetchall() == [(v2["id"],)]


def test_expire_entire_session(monkeypatch):
    now = 1_800_000_000
    monkeypatch.setattr(store.time, "time", lambda: now)
    old, recent = visit(), visit()
    store.record(old, "visit")
    now += store.RETENTION - 1
    store.record(old, "search")
    store.record(recent, "visit")
    assert len(store.read_events()[0]) == 3
    now += 1
    assert [event["id"] for event in store.read_events()[0]] == [recent["id"]]


def test_concurrent_sessions():
    def writer(v):
        return store.record(v, "visit") and store.record(v, "search")
    with ThreadPoolExecutor(6) as pool:
        assert all(pool.map(writer, [visit() for _ in range(25)]))
    assert len(store.read_events()[0]) == 50


def test_configured_database_outage_never_writes_locally(monkeypatch):
    monkeypatch.setenv("TF_ANALYTICS_DATABASE_URL", "example")
    def offline(url):
        raise ConnectionError()
    monkeypatch.setattr(store, "_postgres", offline)
    with pytest.raises(ConnectionError):
        store.record(visit(), "visit")
    assert not store.LOCAL_DB.exists()

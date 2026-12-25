import json
from datetime import datetime
from time import time

from streamlit.testing.v1 import AppTest

from tf_dashboard import UK, summarise


def visit(ts):
    return dict(id="private-id", ts=ts, source="cv", city="London", country="UK",
                lat=51.5, lon=-0.1, network="Example", browser="Firefox", os="Linux",
                kind="visit", title="", link="")


def test_uk_visit_day_and_tender_deduplication():
    start = datetime(2026, 6, 1, 0, 5, tzinfo=UK)
    ts = int(start.timestamp())  # Still May in UTC.
    session = visit(ts)
    item = dict(session, kind="details", title="Library", link="notice", ts=ts + 3)
    events = [
        item, session, session, dict(item, kind="open", ts=ts + 63),
        dict(item, id="orphan"), dict(session, id="different", source="direct"),
        dict(session, id="yesterday", ts=ts - 3600),
    ]
    visits, items = summarise(events, start.date(), start.date(), "cv")
    assert len(visits) == 1 and len(items) == 2
    assert visits.iloc[0][["views", "details", "open", "span"]].tolist() == [1, 1, 1, 63]


def dashboard(events):
    app = AppTest.from_string(
        "import streamlit as st, tf_dashboard as dashboard\n"
        "dashboard.render(st.session_state['events'], persistent=False)"
    )
    app.session_state["events"] = events
    app.run()
    assert not app.exception
    return app


def test_empty_report_offers_real_links_only():
    app = dashboard([])
    assert [m.value for m in app.metric] == ["0", "—", "0", "0", "—"]
    assert not app.dataframe
    assert {c.value for c in app.code} == {
        f"https://tenderfinder.streamlit.app/?ref={s}" for s in ("cv", "gcf", "revera", "linkedin")
    }


def test_single_visit_without_location_or_actions():
    app = dashboard([dict(visit(int(time())), lat=None, lon=None)])
    assert [m.value for m in app.metric] == ["1", "0%", "0", "0", "—"]
    app.session_state["tf_report"] = "Locations"
    app.run()
    assert not app.exception and not app.get("deck_gl_json_chart")


def test_report_projection_filters_and_map_aggregation():
    ts = int(time()) - 120
    session = visit(ts)
    link = "https://www.find-tender.service.gov.uk/Notice/123456-2026"
    app = dashboard([session, dict(session, id="second", source="other"),
                     dict(session, ts=ts + 65, kind="open", link=link, title="Library")])
    assert [m.value for m in app.metric] == ["2", "50%", "1", "0", "1m 05s"]
    for tab in ("Visits", "Tenders", "Locations"):
        app.session_state["tf_report"] = tab
        app.run()
        assert not app.exception
        assert "private-id" not in app.dataframe[0].value.to_json()
        if tab == "Tenders":
            assert app.dataframe[0].value.Notice.tolist() == [link]
    deck = json.loads(app.get("deck_gl_json_chart")[0].proto.json)
    points = deck["layers"][0]["data"]
    assert len(points) == 1 and points[0]["visits"] == 2
    assert set(points[0]) == {"visits", "radius", "lon", "lat"}
    app.selectbox[0].select("other").run()
    assert app.metric[-1].value == "—"
    app.selectbox[0].select("gcf").run()
    assert not app.exception and app.metric[0].value == "0"

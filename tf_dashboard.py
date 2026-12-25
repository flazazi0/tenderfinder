"""Owner-only reports. The caller authenticates before loading any events."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

from tf_events import SOURCES

UK = ZoneInfo("Europe/London")
LABELS = {"cv": "CV", "gcf": "GCF", "linkedin": "LinkedIn", "revera": "Revera",
          "direct": "Untagged", "other": "Other"}
ACTIVITY = {"details": "Details opened", "open": "Official links clicked",
            "download": "Downloads", "search": "Searches", "region": "Region changes",
            "filter": "List changes"}


def summarise(events, start, end, source=None):
    """Attribute a visit's actions to the day of opt-in, including across midnight."""
    frame = pd.DataFrame(events).sort_values("ts", kind="stable")
    visits = frame[frame.kind == "visit"].drop_duplicates("id").set_index("id")
    visits["started"] = pd.to_datetime(visits.ts, unit="s", utc=True).dt.tz_convert(UK)
    visits = visits[visits.started.dt.date.between(start, end)].copy()
    if source:
        visits = visits[visits.source == source].copy()

    actions = frame[frame.id.isin(visits.index) & frame.kind.isin(ACTIVITY)]
    if not actions.empty:
        actions = actions[actions.ts >= actions.id.map(visits.ts)]
    counts = actions.groupby(["id", "kind"]).size().unstack(fill_value=0)
    visits[list(ACTIVITY)] = counts.reindex(index=visits.index, columns=ACTIVITY, fill_value=0)
    visits["span"] = actions.groupby("id").ts.max() - visits.ts
    visits["engaged"] = visits.span.notna()
    tenders = actions[actions.kind.isin(["details", "open"]) & actions.link.ne("")].copy()
    visits["views"] = tenders.groupby("id").link.nunique().reindex(visits.index, fill_value=0)
    return visits.sort_values("ts", ascending=False), tenders


def _duration(seconds):
    if pd.isna(seconds):
        return "—"
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"


def _metrics(visits=None):
    count = len(visits) if visits is not None else 0
    rate = f"{visits.engaged.mean():.0%}" if count else "—"
    views = visits.views.sum() if count else 0
    downloads = visits.download.sum() if count else 0
    span = visits.span.median() if count and visits.engaged.any() else None
    metrics = (
        ("Visits", f"{count:,}", "Each consenting session counts once. A reload starts a new session."),
        ("Engagement rate", rate, "Share of visits with at least one tracked action."),
        ("Tender views", f"{views:,}", "A detail panel or official link opened, once per tender per visit."),
        ("Downloads", f"{downloads:,}", "Clicks on Download list. File transfer is unconfirmed."),
        ("Median span", _duration(span),
         "Time between consent and last action for engaged visits. Includes idle time."),
    )
    for col, (name, value, help_text) in zip(st.columns(len(metrics)), metrics):
        col.metric(name, value, help=help_text, border=True)


def _overview(visits, start, end):
    left, right = st.columns([3, 2])
    with left, st.card("Daily visits"):
        daily = visits.groupby(visits.started.dt.date).agg(Visits=("ts", "size"), Engaged=("engaged", "sum"))
        daily = daily.reindex(pd.date_range(start, end).date, fill_value=0)
        daily["Date"] = [d.strftime("%d %b") for d in daily.index]
        base = alt.Chart(daily.reset_index(drop=True)).encode(
            x=alt.X("Date:N", sort=None, title=None, axis=alt.Axis(labelAngle=-40)),
            tooltip=["Date:N", "Visits:Q", "Engaged:Q"],
        )
        bars = base.mark_bar(color="#9cb6db", cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            y=alt.Y("Visits:Q", title=None, axis=alt.Axis(tickMinStep=1)))
        active = base.mark_bar(color="#087e78").encode(y="Engaged:Q")
        st.altair_chart((bars + active).properties(height=210), width="stretch")
        st.caption("Blue shows all visits. Teal shows how many included an action.")
    with right, st.card("Referral performance"):
        referrals = visits.groupby("source").agg(
            Visits=("ts", "size"), Engaged=("engaged", "sum"),
            Views=("views", "sum"), Downloads=("download", "sum"),
        ).sort_values("Visits", ascending=False)
        referrals.index = referrals.index.map(LABELS)
        st.dataframe(referrals.rename_axis("Source").reset_index(), hide_index=True)
        st.caption("Labels describe links. Anyone can open or forward one.")

    st.subheader("Actions")
    totals = visits[list(ACTIVITY)].sum().rename(index=ACTIVITY)
    st.dataframe(totals.to_frame("Count").T, hide_index=True)


def _history(visits, tenders):
    st.caption("Select a visit to see its tender activity. City and network are estimates. "
               "Span measures time from consent to the last recorded action.")
    # Only send display fields. Streamlit can expose hidden dataframe columns.
    rows = pd.DataFrame({
        "Started": visits.started.dt.strftime("%d %b %H:%M %Z"),
        "Source": visits.source.map(LABELS), "City": visits.city,
        "Country": visits.country, "Network": visits.network,
        "Device": visits.browser + " · " + visits.os,
        "Tenders": visits.views, "Downloads": visits.download,
        "Span": visits.span.map(_duration),
    }).reset_index(drop=True)
    selection = st.dataframe(rows, hide_index=True, on_select="rerun",
                             selection_mode="single-row", height="auto").selection.rows
    if selection and selection[0] < len(rows):
        detail = tenders[tenders.id == visits.index[selection[0]]]
        if detail.empty:
            st.caption("No tenders opened during this visit.")
        else:
            times = pd.to_datetime(detail.ts, unit="s", utc=True).dt.tz_convert(UK)
            st.dataframe({"Time": times.dt.strftime("%d %b %H:%M:%S %Z").tolist(),
                          "Action": detail.kind.map(ACTIVITY).tolist(),
                          "Tender": detail.title.tolist()}, hide_index=True)


def _popular(tenders):
    if tenders.empty:
        st.info("No tender details or official links opened in this selection.")
        return
    stats = tenders.groupby("link").agg(Tender=("title", "last"), Visits=("id", "nunique"))
    clicks = tenders.groupby(["link", "kind"]).size().unstack(fill_value=0)
    stats[["Details", "Clicks"]] = clicks.reindex(columns=["details", "open"], fill_value=0)
    st.caption("Visits count each session once per tender. Details and official link clicks include repeats.")
    stats = stats.sort_values(["Visits", "Clicks", "Details"], ascending=False)
    stats["Notice"] = stats.index.where(stats.index.str.startswith("https://www.find-tender.service.gov.uk/Notice/"))
    st.dataframe(stats.reset_index(drop=True), hide_index=True, column_config={
        "Tender": st.column_config.TextColumn(width="large"),
        "Notice": st.column_config.LinkColumn(display_text="View notice"),
    })


def _locations(visits):
    st.caption("Locations estimate the network’s city. VPNs, proxies and mobile networks may point elsewhere. "
               "A network name cannot identify a visitor or confirm their employer.")
    points = visits.groupby(["lon", "lat"]).size().reset_index(name="visits")
    left, right = st.columns([3, 2])
    with left:
        if points.empty:
            st.info("No coordinates available for these visits.")
        else:
            view = pdk.data_utils.compute_view(points[["lon", "lat"]].values.tolist())
            view.zoom = max(0, min(7, view.zoom - 1))
            view.max_zoom = 9
            points["radius"] = 5 + 15 * (points.visits / points.visits.max()) ** 0.5
            layer = pdk.Layer("ScatterplotLayer", points, get_position="[lon, lat]",
                              get_radius="radius", radius_units="pixels", pickable=True,
                              get_fill_color=[8, 126, 120, 190], stroked=True,
                              get_line_color=[255, 255, 255], line_width_min_pixels=2)
            deck = pdk.Deck(layers=[layer], initial_view_state=view, map_style="light",
                            tooltip={"text": "Visits here · {visits}"})
            st.pydeck_chart(deck, height=360)
            st.caption(f"{points.visits.sum():,} of {len(visits):,} visits mapped. Larger circles show more visits.")
    with right:
        places = visits.groupby(["city", "country"]).size().sort_values(ascending=False)
        st.dataframe(places.rename_axis(["City", "Country"]).reset_index(name="Visits"), hide_index=True)


def _links():
    st.subheader("Referral links")
    st.caption("Use the copy icon on a link to share it. A label shows which link was used, even when forwarded.")
    columns = st.columns(2)
    for i, source in enumerate(SOURCES):
        col = columns[i % 2]
        col.markdown(f"**{LABELS[source]}**")
        col.code(f"https://tenderfinder.streamlit.app/?ref={source}", language=None, wrap_lines=True)


def render(events: list[dict], persistent: bool):
    st.html("""
        <section style="background:#102342;color:white;border-left:6px solid #29c5b9;
                       border-radius:12px;padding:1.2rem 1.6rem">
          <h1 style="font-size:clamp(1.6rem,3vw,2.25rem);color:white;padding:0 0 .35rem">
            Tender Finder Analytics</h1>
          Only visits with consent are counted. Dates use UK time.
        </section>
    """)
    if not persistent:
        st.caption("Temporary storage · Restarting or redeploying the app can clear this history.")
    if not events:
        _metrics()
        st.info("No visits recorded yet. Your first visit will appear here when someone accepts analytics.")
        _links()
        return

    today = datetime.now(UK).date()
    first = today - timedelta(days=30)
    dates, channel = st.columns(2)
    period = dates.date_input(
        "Visit start dates", (first, today), first, today, format="DD/MM/YYYY",
        quick_select_options={"Today": (today, today), "Last 7 days": (today - timedelta(days=6), today),
                              "All retained visits": (first, today)})
    source = channel.selectbox("Referral source", ["", *LABELS], format_func=lambda k: LABELS.get(k, "All sources"))
    if not period or len(period) != 2:
        st.info("Select both a start and an end date.")
        return
    visits, tenders = summarise(events, *period, source)
    _metrics(visits)
    if visits.empty:
        st.info("No visits match these dates and source. Try a wider selection.")
        _links()
        return

    overview, history, popular, locations, links = st.tabs(
        ["Overview", "Visits", "Tenders", "Locations", "Referral links"], on_change="rerun", key="tf_report")
    for tab, show, args in ((overview, _overview, (visits, *period)), (history, _history, (visits, tenders)),
                            (popular, _popular, (tenders,)), (locations, _locations, (visits,)), (links, _links, ())):
        if tab.open:
            with tab:
                show(*args)
    st.caption("IP geolocation by [DB-IP](https://db-ip.com/) · "
               "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · Rounded coordinates")

"""Session-only consent and callbacks for Tender Finder's private analytics."""

from uuid import uuid4

import streamlit as st

SOURCES = ("cv", "gcf", "linkedin", "revera")


def referral(raw):
    """Discard arbitrary query text, including email addresses and tracking IDs."""
    value = str(raw or "").strip().lower()
    return value if value in SOURCES else ("other" if value else "direct")


def _record(visit, kind, tender=None):
    try:
        from tf_store import record

        return record(visit, kind, tender)
    except Exception:
        # Analytics must not interrupt a tender search or disclose request data.
        return False


def _allow():
    state = st.session_state
    if state.get("_tf_visit") or state.get("_tf_delete"):
        return
    state["_tf_decided"] = True
    try:
        from tf_geo import describe

        info = describe(st.context.ip_address, st.context.headers.get("User-Agent", ""))
    except Exception:
        info = dict(country="Unknown", city="Unknown", lat=None, lon=None,
                    network="Unknown", browser="Unknown", os="Unknown")
    visit = dict(info, id=uuid4().hex, source=referral(st.query_params.get("ref")))
    if _record(visit, "visit"):
        state["_tf_visit"] = visit
    else:
        state["_tf_message"] = "Analytics unavailable. You can continue browsing."


def _decline():
    st.session_state["_tf_decided"] = True


def _withdraw():
    """Stop recording immediately. Keep only the ID if erasure needs a retry."""
    state = st.session_state
    visit = state.pop("_tf_visit", None)
    if visit:
        state["_tf_delete"] = visit["id"]
    if state.get("_tf_delete"):
        try:
            from tf_store import forget

            if forget(state["_tf_delete"]):
                del state["_tf_delete"]
                state["_tf_message"] = "This visit's analytics have been deleted."
        except Exception:
            pass  # The retry action remains visible below.


def privacy_controls():
    """Show equal choices without blocking any of the site. Return opt-in state."""
    state = st.session_state
    active = bool(state.get("_tf_visit"))
    decided = state.get("_tf_decided", False)
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        if not decided:
            st.caption("Share approximate location and usage for analytics?")
            st.button("Allow", on_click=_allow)
            st.button("Decline", on_click=_decline)
        status = " · analytics on" if active else " · analytics off"
        with st.popover("Privacy" + (status if decided else ""), type="tertiary"):
            st.markdown("**Optional analytics for this visit**")
            st.write(
                "With your permission, Tender Finder uses part of your IP address "
                "on the server to estimate your city, country and network. These "
                "estimates may be inaccurate."
            )
            st.write(
                "We save these estimates, a random visit ID, browser and OS family, "
                "referral label and when you search, filter or download. We also "
                "record which tender details and links you open. Analytics exclude "
                "your IP, search terms and filter values."
            )
            st.write(
                "Farés Lazazi Attig uses this private 30-day history to improve "
                "Tender Finder. Older records are cleared on next access. You can "
                "withdraw here and delete this visit until you reload the page. "
                "Reloading resets your choice."
            )
            st.caption(
                "IP geolocation by [DB-IP](https://db-ip.com/) · "
                "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · "
                "Coordinates rounded to one decimal place."
            )
            if active:
                st.button("Stop and delete this visit", on_click=_withdraw)
            elif decided and not state.get("_tf_delete"):
                st.button("Allow for this visit", on_click=_allow)
    if state.get("_tf_delete"):
        st.warning("Analytics are off. This visit's data could not be deleted yet.")
        st.button("Retry deletion", on_click=_withdraw)
    message = state.pop("_tf_message", None)
    if message:
        st.caption(message)
    return active


def track(kind, tender=None):
    """Only Streamlit callbacks record activity. Ordinary reruns have no effect."""
    visit = st.session_state.get("_tf_visit")
    if visit:
        _record(visit, kind, tender)


def search_changed():
    if st.session_state.get("tender_search", "").strip():
        track("search")


def details_changed(key, tender):
    if st.session_state.get(key):
        track("details", tender)

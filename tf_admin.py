"""Owner route. Only the verifier of a randomly generated 256-bit key is public."""

import hashlib
import hmac
import re
import time

import streamlit as st

VERIFIER = "cc9e8ab6c296bcd010ff5ec1153d315d336cbcd02979341dda1344839237fc44"
IDLE_SECONDS = 30 * 60


def _verifier():
    import tf_store

    return tf_store.setting("TF_OWNER_SHA256", VERIFIER)


def _valid(key, verifier):
    if not isinstance(verifier, str) or not re.fullmatch(r"[0-9a-f]{64}", verifier):
        return False
    digest = hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, verifier)


def _authorised():
    auth = st.session_state.get("_tf_auth")
    return bool(auth and time.monotonic() < auth[0] and auth[1] == _verifier())


def _login():
    state = st.session_state
    key = state.pop("_tf_owner_key", "")
    now = time.monotonic()
    if now < state.get("_tf_next_try", 0):
        state["_tf_error"] = "Please wait a few seconds before trying again."
        return
    verifier = _verifier()
    if _valid(key, verifier):
        state["_tf_auth"] = (now + IDLE_SECONDS, verifier)
        state.pop("_tf_error", None)
    else:
        state["_tf_next_try"] = now + 3
        state["_tf_error"] = "That access key wasn’t recognised."


def _logout():
    st.session_state.pop("_tf_auth", None)


@st.fragment(run_every="1m")
def _expiry():
    # Rerun the entire app to clear a dashboard left open on an unattended screen.
    if not _authorised():
        st.rerun()


def run():
    if not _authorised():
        _logout()
        with st.container(horizontal_alignment="center"), st.container(width=480):
            st.html("""
                <div style="background:#102342;color:#fff;border-left:6px solid #29c5b9;
                            border-radius:12px;padding:1.4rem 1.6rem">
                  <div style="color:#85eadd;font-size:0.875rem;font-weight:600">OWNER ACCESS</div>
                  <h1 style="color:#fff;font-size:1.8rem;padding:.4rem 0 0">Tender Finder Analytics</h1>
                </div>
            """)
            with st.form("owner", clear_on_submit=True):
                st.text_input("Access key", type="password", key="_tf_owner_key", max_chars=256)
                st.form_submit_button("Sign in", type="primary", on_click=_login, width="stretch")
            if error := st.session_state.pop("_tf_error", None):
                st.error(error)
            st.caption("Sessions lock after 30 minutes of inactivity.")
            st.markdown("[Return to Tender Finder](https://tenderfinder.streamlit.app/)")
        return

    st.session_state["_tf_auth"] = (time.monotonic() + IDLE_SECONDS, _verifier())
    _expiry()
    with st.container(horizontal=True, horizontal_alignment="right"):
        st.button("Refresh", icon=":material/refresh:")
        st.button("Sign out", on_click=_logout, icon=":material/logout:")

    import tf_store
    from tf_dashboard import render

    try:
        events, persistent = tf_store.read_events()
    except Exception:
        st.error("Analytics storage is unavailable. Check the database settings and refresh.")
        return
    render(events, persistent)

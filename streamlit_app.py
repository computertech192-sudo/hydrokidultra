import requests
import streamlit as st

# Point to your Flask server IP (update if your Wi-Fi or hotspot IP changes)
API_BASE = "http://192.168.68.109:5000"

st.set_page_config(page_title="HydroKid Ultra", page_icon="💧", layout="centered")


def fetch_json(endpoint: str):
    try:
        res = requests.get(f"{API_BASE}{endpoint}", timeout=3)
        res.raise_for_status()
        return res.json(), True
    except Exception as exc:
        return {"error": str(exc)}, False


def post_json(endpoint: str, payload: dict | None = None):
    try:
        res = requests.post(f"{API_BASE}{endpoint}", json=payload or {}, timeout=3)
        res.raise_for_status()
        return res.json(), True
    except Exception as exc:
        return {"error": str(exc)}, False


if "last_sip_count" not in st.session_state:
    st.session_state.last_sip_count = None
if "last_refill_count" not in st.session_state:
    st.session_state.last_refill_count = None
if "last_alert" not in st.session_state:
    st.session_state.last_alert = ""

status_data, ok_status = fetch_json("/api/status")
weekly_data, ok_weekly = fetch_json("/api/weekly")

st.title("HydroKid Ultra")
if ok_status:
    st.caption(f"Connected to {API_BASE}")
else:
    st.error(f"Cannot reach Flask server at {API_BASE}: {status_data.get('error', '')}")

if ok_status:
    sip_count = status_data.get("sip_count", 0)
    refill_count = status_data.get("refill_count", 0)
    alert_text = status_data.get("alert", "")

    if st.session_state.last_sip_count is not None and sip_count > st.session_state.last_sip_count:
        st.toast(
            f"New sip recorded! Total today: {status_data.get('total_consumed_ml', 0)} ml",
            icon="💧",
        )
    if st.session_state.last_refill_count is not None and refill_count > st.session_state.last_refill_count:
        st.toast("Bottle refill detected!", icon="🔄")
    if alert_text and alert_text != st.session_state.last_alert:
        st.toast(f"Hydration alert: {alert_text}", icon="⚠️")

    st.session_state.last_sip_count = sip_count
    st.session_state.last_refill_count = refill_count
    st.session_state.last_alert = alert_text

    if alert_text:
        st.warning(f"Alert: {alert_text}")

page = st.radio(
    "Navigation",
    ["1. Live & Alerts", "2. Sip & Refill", "3. Weekly & Settings"],
    horizontal=True,
    label_visibility="collapsed",
)

# ---------------- PAGE 1: LIVE & ALERTS ----------------
if page == "1. Live & Alerts":
    if ok_status:
        consumed = status_data.get("total_consumed_ml", 0)
        goal = status_data.get("daily_goal_ml", 1500)
        sips = status_data.get("sip_count", 0)
        refills = status_data.get("refill_count", 0)
        remaining = max(0, goal - consumed)
        progress = min(1.0, consumed / goal) if goal > 0 else 0.0

        col1, col2 = st.columns(2)
        col1.metric("Consumed Today", f"{consumed} ml", f"{consumed / 1000:.2f} L")
        col2.metric("Remaining Goal", f"{remaining} ml", f"Goal: {goal} ml")

        st.progress(progress)
        st.write(f"**Sips:** {sips}  |  **Refills:** {refills}")

        if st.button("Send Test Sip", use_container_width=True):
            _, ok_test = post_json("/api/test-sip")
            if ok_test:
                st.rerun()
            else:
                st.error("Failed to trigger /api/test-sip")

# ---------------- PAGE 2: SIP & REFILL ----------------
elif page == "2. Sip & Refill":
    st.subheader("Sip & Refill Activity Log")
    if ok_status:
        history = status_data.get("history", [])
        if not history:
            st.info("No sip or refill events recorded yet.")
        else:
            for item in reversed(history[-20:]):
                if isinstance(item, dict):
                    ev = item.get("event", item.get("type", "EVENT"))
                    ml = item.get("volume_ml", item.get("ml", ""))
                    ts = item.get("timestamp", item.get("time", ""))
                    st.write(f"• **{ev}** — {ml} ml  `{ts}`")
                else:
                    st.write(f"• {item}")

# ---------------- PAGE 3: WEEKLY & SETTINGS ----------------
elif page == "3. Weekly & Settings":
    st.subheader("Weekly Intake Summary")
    if ok_weekly:
        days = weekly_data.get("days", weekly_data)
        if isinstance(days, dict):
            st.bar_chart(days)
        else:
            st.json(weekly_data)

    st.divider()
    st.subheader("Settings & Controls")
    current_goal = status_data.get("daily_goal_ml", 1500) if ok_status else 1500
    new_goal = st.number_input(
        "Daily Goal (ml)",
        min_value=250,
        max_value=10000,
        step=50,
        value=int(current_goal),
    )

    if st.button("Save Daily Goal", use_container_width=True):
        _, ok_set = post_json("/api/settings", {"daily_goal_ml": int(new_goal)})
        if ok_set:
            st.success("Daily goal updated.")
            st.rerun()
        else:
            st.error("Could not update /api/settings")

    if st.button("Reset Today's Data", use_container_width=True):
        _, ok_rst = post_json("/api/reset")
        if ok_rst:
            st.success("Today's data reset.")
            st.rerun()
        else:
            st.error("Could not call /api/reset")
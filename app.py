import json
import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = (
    os.path.join(BASE_DIR, "templates")
    if os.path.isdir(os.path.join(BASE_DIR, "templates"))
    else BASE_DIR
)

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.secret_key = os.environ.get("HYDROKID_SECRET", "hydrokid-ultra-dev-secret-change-me")

DB_PATH = os.path.join(BASE_DIR, "hydrokid.db")

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now_str():
    return datetime.now().strftime("%H:%M:%S")


def today_key():
    return WEEKDAYS[datetime.now().weekday()]


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role_label TEXT DEFAULT 'Hydration Member',
                age_group TEXT DEFAULT '13-17 yrs',
                daily_goal_ml REAL DEFAULT 1500.0,
                drink_threshold_g REAL DEFAULT 15.0,
                bottle_tare_g REAL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetry_state (
                user_id INTEGER PRIMARY KEY,
                current_weight_g REAL DEFAULT 0.0,
                bottle_present INTEGER DEFAULT 0,
                bottle_baseline_g REAL DEFAULT 0.0,
                total_consumed_ml REAL DEFAULT 0.0,
                sip_count INTEGER DEFAULT 0,
                refill_count INTEGER DEFAULT 0,
                alert_message TEXT,
                last_event_json TEXT,
                history_json TEXT,
                weekly_json TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """
        )

        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", ("demo@hydrokid.app",)
        ).fetchone()
        if not existing:
            cur = conn.execute(
                """
                INSERT INTO users (
                    email, password_hash, full_name, role_label, age_group,
                    daily_goal_ml, drink_threshold_g, bottle_tare_g, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "demo@hydrokid.app",
                    generate_password_hash("hydrokid123"),
                    "Alex Rivera",
                    "Smart Coaster User",
                    "13-17 yrs",
                    1500.0,
                    15.0,
                    0.0,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            uid = cur.lastrowid
            default_weekly = {
                d: (
                    1250.0
                    if d == "Mon"
                    else 1420.0
                    if d == "Tue"
                    else 980.0
                    if d == "Wed"
                    else 0.0
                )
                for d in WEEKDAYS
            }
            conn.execute(
                """
                INSERT INTO telemetry_state (
                    user_id, current_weight_g, bottle_present, bottle_baseline_g,
                    total_consumed_ml, sip_count, refill_count, alert_message,
                    last_event_json, history_json, weekly_json
                ) VALUES (?, 0.0, 0, 0.0, 0.0, 0, 0, NULL, NULL, ?, ?)
                """,
                (uid, json.dumps([]), json.dumps(default_weekly)),
            )


def login_required(view_fn):
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required"}), 401
            return redirect(url_for("login_page"))
        return view_fn(*args, **kwargs)

    return wrapped


def load_state_bundle(user_id):
    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        st = conn.execute(
            "SELECT * FROM telemetry_state WHERE user_id = ?", (user_id,)
        ).fetchone()
        if not st:
            weekly = {d: 0.0 for d in WEEKDAYS}
            conn.execute(
                """
                INSERT INTO telemetry_state (
                    user_id, current_weight_g, bottle_present, bottle_baseline_g,
                    total_consumed_ml, sip_count, refill_count, alert_message,
                    last_event_json, history_json, weekly_json
                ) VALUES (?, 0.0, 0, 0.0, 0.0, 0, 0, NULL, NULL, ?, ?)
                """,
                (user_id, json.dumps([]), json.dumps(weekly)),
            )
            st = conn.execute(
                "SELECT * FROM telemetry_state WHERE user_id = ?", (user_id,)
            ).fetchone()

    history = json.loads(st["history_json"] or "[]")
    weekly = json.loads(st["weekly_json"] or "{}")
    for d in WEEKDAYS:
        weekly.setdefault(d, 0.0)
    last_event = json.loads(st["last_event_json"]) if st["last_event_json"] else None

    initials = (
        "".join(part[0].upper() for part in user["full_name"].split()[:2]) or "HK"
    )

    return {
        "user": {
            "id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role_label": user["role_label"],
            "age_group": user["age_group"],
            "initials": initials,
        },
        "current_weight_g": round(float(st["current_weight_g"]), 1),
        "bottle_present": bool(st["bottle_present"]),
        "total_consumed_ml": round(float(st["total_consumed_ml"]), 1),
        "sip_count": int(st["sip_count"]),
        "refill_count": int(st["refill_count"]),
        "daily_goal_ml": float(user["daily_goal_ml"]),
        "drink_threshold_g": float(user["drink_threshold_g"]),
        "bottle_tare_g": float(user["bottle_tare_g"]),
        "alert": st["alert_message"],
        "last_event": last_event,
        "history": history,
        "weekly": weekly,
    }


def append_event(conn, user_id, event_type, message):
    st = conn.execute(
        "SELECT history_json FROM telemetry_state WHERE user_id = ?", (user_id,)
    ).fetchone()
    history = json.loads(st["history_json"] or "[]")
    ev = {"time": now_str(), "event": event_type, "message": message}
    history.insert(0, ev)
    history = history[:40]
    conn.execute(
        "UPDATE telemetry_state SET last_event_json = ?, history_json = ? WHERE user_id = ?",
        (json.dumps(ev), json.dumps(history), user_id),
    )


# ================= PAGE ROUTES =================


@app.route("/login", methods=["GET", "POST"])
def login_page():
    if session.get("user_id"):
        return redirect(url_for("dashboard_page"))

    error = None
    mode = request.form.get("mode", "login") if request.method == "POST" else "login"

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if mode == "register":
            full_name = (request.form.get("full_name") or "").strip() or "HydroKid User"
            age_group = (request.form.get("age_group") or "13-17 yrs").strip()
            daily_goal = float(request.form.get("daily_goal_ml") or 1500.0)

            if not email or len(password) < 6:
                error = "Enter a valid email and a password of at least 6 characters."
            else:
                try:
                    with get_db() as conn:
                        cur = conn.execute(
                            """
                            INSERT INTO users (
                                email, password_hash, full_name, role_label, age_group,
                                daily_goal_ml, drink_threshold_g, bottle_tare_g, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                email,
                                generate_password_hash(password),
                                full_name,
                                "Hydration Member",
                                age_group,
                                max(200.0, daily_goal),
                                15.0,
                                0.0,
                                datetime.now().isoformat(timespec="seconds"),
                            ),
                        )
                        uid = cur.lastrowid
                        weekly = {d: 0.0 for d in WEEKDAYS}
                        conn.execute(
                            """
                            INSERT INTO telemetry_state (
                                user_id, current_weight_g, bottle_present, bottle_baseline_g,
                                total_consumed_ml, sip_count, refill_count, alert_message,
                                last_event_json, history_json, weekly_json
                            ) VALUES (?, 0.0, 0, 0.0, 0.0, 0, 0, NULL, NULL, ?, ?)
                            """,
                            (uid, json.dumps([]), json.dumps(weekly)),
                        )
                        append_event(
                            conn, uid, "ACCOUNT", f"Profile created for {full_name}"
                        )
                    session["user_id"] = uid
                    return redirect(url_for("dashboard_page"))
                except sqlite3.IntegrityError:
                    error = "An account with that email already exists."
        else:
            with get_db() as conn:
                user = conn.execute(
                    "SELECT * FROM users WHERE email = ?", (email,)
                ).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session["user_id"] = user["id"]
                return redirect(url_for("dashboard_page"))
            error = "Invalid email or password."

    return render_template("login.html", error=error, mode=mode)


@app.route("/logout")
def logout_page():
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/")
@login_required
def dashboard_page():
    return render_template("index.html")


@app.route("/analytics")
@login_required
def analytics_page():
    return render_template("analytics.html")


@app.route("/settings")
@login_required
def settings_page():
    return render_template("settings.html")


# ================= API ROUTES =================


@app.route("/api/status", methods=["GET"])
@login_required
def api_status():
    return jsonify(load_state_bundle(session["user_id"]))


@app.route("/api/weight", methods=["POST"])
@login_required
def api_weight():
    data = request.get_json(silent=True) or {}
    if "weight_g" not in data:
        return jsonify({"error": "Missing weight_g"}), 400

    uid = session["user_id"]
    raw_g = max(0.0, float(data["weight_g"]))

    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        st = conn.execute(
            "SELECT * FROM telemetry_state WHERE user_id = ?", (uid,)
        ).fetchone()

        tare_g = float(user["bottle_tare_g"])
        net_g = max(0.0, raw_g - tare_g)
        threshold = max(1.0, float(user["drink_threshold_g"]))

        bottle_present = int(st["bottle_present"])
        baseline = float(st["bottle_baseline_g"])
        consumed = float(st["total_consumed_ml"])
        sips = int(st["sip_count"])
        refills = int(st["refill_count"])
        weekly = json.loads(st["weekly_json"] or "{}")
        for d in WEEKDAYS:
            weekly.setdefault(d, 0.0)
        day_k = today_key()

        if not bottle_present and net_g > 35.0:
            bottle_present = 1
            baseline = net_g
            append_event(
                conn, uid, "BOTTLE", f"Bottle placed on coaster ({net_g:.1f} g net)"
            )
        elif bottle_present and net_g < 15.0:
            bottle_present = 0
            baseline = 0.0
            append_event(conn, uid, "BOTTLE", "Bottle removed from coaster")
        elif bottle_present:
            diff = baseline - net_g
            if diff >= threshold:
                drunk_ml = round(diff, 1)
                consumed += drunk_ml
                sips += 1
                baseline = net_g
                weekly[day_k] = round(float(weekly.get(day_k, 0.0)) + drunk_ml, 1)
                conn.execute(
                    "UPDATE telemetry_state SET alert_message = NULL WHERE user_id = ?",
                    (uid,),
                )
                append_event(
                    conn,
                    uid,
                    "DRINK",
                    f"Logged {drunk_ml:.1f} ml sip (total {consumed:.0f} ml)",
                )
            elif (net_g - baseline) > 25.0:
                added_g = net_g - baseline
                refills += 1
                baseline = net_g
                append_event(
                    conn,
                    uid,
                    "REFILL",
                    f"Bottle refilled (+{added_g:.1f} g, now {net_g:.1f} g)",
                )

        conn.execute(
            """
            UPDATE telemetry_state
            SET current_weight_g = ?, bottle_present = ?, bottle_baseline_g = ?,
                total_consumed_ml = ?, sip_count = ?, refill_count = ?, weekly_json = ?
            WHERE user_id = ?
            """,
            (
                net_g,
                bottle_present,
                baseline,
                consumed,
                sips,
                refills,
                json.dumps(weekly),
                uid,
            ),
        )

    return jsonify(load_state_bundle(uid))


@app.route("/api/reminder", methods=["POST"])
@login_required
def api_reminder():
    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or "Time to drink water!").strip()
    uid = session["user_id"]
    with get_db() as conn:
        conn.execute(
            "UPDATE telemetry_state SET alert_message = ? WHERE user_id = ?",
            (msg, uid),
        )
        append_event(conn, uid, "REMINDER", msg)
    return jsonify({"ok": True, "alert": msg})


@app.route("/api/settings", methods=["POST"])
@login_required
def api_settings():
    data = request.get_json(silent=True) or {}
    uid = session["user_id"]

    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

        full_name = (
            (data["full_name"].strip() or user["full_name"])
            if "full_name" in data and isinstance(data["full_name"], str)
            else user["full_name"]
        )
        role_label = (
            (data["role_label"].strip() or user["role_label"])
            if "role_label" in data and isinstance(data["role_label"], str)
            else user["role_label"]
        )
        age_group = (
            (data["age_group"].strip() or user["age_group"])
            if "age_group" in data and isinstance(data["age_group"], str)
            else user["age_group"]
        )
        daily_goal = (
            max(100.0, float(data["daily_goal_ml"]))
            if data.get("daily_goal_ml") is not None
            else float(user["daily_goal_ml"])
        )
        threshold = (
            max(1.0, float(data["drink_threshold_g"]))
            if data.get("drink_threshold_g") is not None
            else float(user["drink_threshold_g"])
        )
        bottle_tare = (
            max(0.0, float(data["bottle_tare_g"]))
            if data.get("bottle_tare_g") is not None
            else float(user["bottle_tare_g"])
        )

        conn.execute(
            """
            UPDATE users
            SET full_name = ?, role_label = ?, age_group = ?,
                daily_goal_ml = ?, drink_threshold_g = ?, bottle_tare_g = ?
            WHERE id = ?
            """,
            (full_name, role_label, age_group, daily_goal, threshold, bottle_tare, uid),
        )

        if data.get("clear_alert"):
            conn.execute(
                "UPDATE telemetry_state SET alert_message = NULL WHERE user_id = ?",
                (uid,),
            )

        if data.get("reset_today"):
            st = conn.execute(
                "SELECT weekly_json FROM telemetry_state WHERE user_id = ?", (uid,)
            ).fetchone()
            weekly = json.loads(st["weekly_json"] or "{}")
            weekly[today_key()] = 0.0
            conn.execute(
                """
                UPDATE telemetry_state
                SET total_consumed_ml = 0.0, sip_count = 0, refill_count = 0,
                    alert_message = NULL, history_json = ?, weekly_json = ?
                WHERE user_id = ?
                """,
                (json.dumps([]), json.dumps(weekly), uid),
            )
            append_event(conn, uid, "RESET", "Today's session counters cleared")

    return jsonify(load_state_bundle(uid))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
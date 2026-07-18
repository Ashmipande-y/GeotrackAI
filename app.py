from flask import Flask, render_template, request, redirect, session, jsonify
import sqlite3, math, pickle, datetime, random, time, os, threading

# ---------------- APP CONFIG ----------------

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "secret123")
app.config["TEMPLATES_AUTO_RELOAD"] = True

USERNAME = os.environ.get("APP_USERNAME", "admin")
PASSWORD = os.environ.get("APP_PASSWORD", "1234")

DB_PATH = os.environ.get("DB_PATH", "database.db")

# ---------------- LOAD ML MODEL ----------------
# train_model.py saves a dict: {"model": <estimator>, "features": [...], "version": ...}
# and the estimator expects 8 features. Unpack it properly here instead of
# calling predict_proba() directly on the raw pickle object.

with open("model.pkl", "rb") as f:
    _model_package = pickle.load(f)

if isinstance(_model_package, dict) and "model" in _model_package:
    ml_model = _model_package["model"]
    MODEL_FEATURES = _model_package.get(
        "features",
        ["distance", "speed", "hour", "acceleration", "turn_rate", "idle_time", "night", "weekend"],
    )
else:
    # fallback in case an older, unwrapped model.pkl is used
    ml_model = _model_package
    MODEL_FEATURES = ["distance", "speed", "hour"]

# ---------------- OPTIONAL SMS SETUP ----------------

# Controlled by env var so a deploy with no Twilio credentials configured
# doesn't crash the whole app at import time. Defaults to off.
ENABLE_SMS = os.environ.get("ENABLE_SMS", "False") == "True"

# cooldown dictionary (prevents spam alerts)
last_sent = {}
ALERT_COOLDOWN = 300   # seconds (5 minutes)

client = None

if ENABLE_SMS:
    try:
        from twilio.rest import Client

        ACCOUNT = os.environ.get("TWILIO_ACCOUNT_SID", "")
        TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
        FROM_PHONE = os.environ.get("TWILIO_FROM_PHONE", "")
        TO_PHONE = os.environ.get("TWILIO_TO_PHONE", "")

        if not (ACCOUNT and TOKEN and FROM_PHONE and TO_PHONE):
            print("SMS disabled: ENABLE_SMS=True but Twilio env vars are missing.")
            ENABLE_SMS = False
        else:
            client = Client(ACCOUNT, TOKEN)
    except Exception as e:
        print("SMS disabled: Twilio client failed to initialize:", e)
        ENABLE_SMS = False


def send_sms(vehicle_id, msg):
    if not ENABLE_SMS or client is None:
        print("SMS disabled:", msg)
        return

    now = time.time()

    # prevent spam for same vehicle
    if vehicle_id in last_sent:
        if now - last_sent[vehicle_id] < ALERT_COOLDOWN:
            return

    try:
        client.messages.create(
            body=msg,
            from_=FROM_PHONE,
            to=TO_PHONE
        )

        last_sent[vehicle_id] = now
        print("SMS SENT:", msg)

    except Exception as e:
        print("SMS ERROR:", e)


# ---------------- LOGIN PAGE ----------------

@app.route("/", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        if request.form["username"] == USERNAME and request.form["password"] == PASSWORD:
            session["user"] = USERNAME
            return redirect("/dashboard")

    return render_template("login.html")


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
def dashboard():

    if "user" not in session:
        return redirect("/")

    return render_template("dashboard.html")


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/")


# ---------------- AI RISK CALCULATION ----------------

def risk_score(lat, lon):

    center_lat = 12.9716
    center_lon = 77.5946

    # distance from site center
    dist = math.sqrt((lat - center_lat)**2 + (lon - center_lon)**2) * 111000

    speed = random.randint(0, 60)
    hour = datetime.datetime.now().hour
    day = datetime.datetime.now().weekday()

    # ml_model was trained on 8 features (see train_model.py). We only have
    # live values for distance/speed/hour, so fill the behavioral features
    # with neutral/derived defaults rather than feeding it a 3-value row.
    feature_row = {
        "distance": dist,
        "speed": speed,
        "hour": hour,
        "acceleration": 0.0,
        "turn_rate": 0.0,
        "idle_time": 0.0,
        "night": 1 if hour > 20 or hour < 5 else 0,
        "weekend": 1 if day >= 5 else 0,
    }

    row = [feature_row[f] for f in MODEL_FEATURES]
    prob = ml_model.predict_proba([row])[0][1]

    return int(prob * 100)


# ---------------- DATABASE ----------------

db_lock = threading.Lock()


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return conn


def init_db():
    with db_lock:
        conn = get_db()
        conn.execute("""CREATE TABLE IF NOT EXISTS logs(
            id TEXT, lat REAL, lon REAL, status TEXT, time REAL)""")
        conn.commit()
        conn.close()


# ---------------- BACKGROUND VEHICLE SIMULATOR ----------------
# On Render's free tier only the single web process defined in render.yaml
# runs, so simulator.py (a separate always-running script) never executes
# in production. Run the same logic as a background thread inside the web
# process instead, so /data always has fresh rows to serve.

SITE_LAT = 12.9716
SITE_LON = 77.5946
SIM_RADIUS = 500


def _distance(a, b, c, d):
    return math.sqrt((a - c) ** 2 + (b - d) ** 2) * 111000


def simulate_vehicles():
    vehicles = [["V1", SITE_LAT, SITE_LON],
                ["V2", SITE_LAT, SITE_LON],
                ["V3", SITE_LAT, SITE_LON]]

    while True:
        with db_lock:
            conn = get_db()
            for v in vehicles:
                v[1] += random.uniform(-0.001, 0.001)
                v[2] += random.uniform(-0.001, 0.001)

                status = "ALERT" if _distance(SITE_LAT, SITE_LON, v[1], v[2]) > SIM_RADIUS else "SAFE"

                conn.execute(
                    "INSERT INTO logs VALUES (?,?,?,?,?)",
                    (v[0], v[1], v[2], status, time.time()),
                )
            conn.commit()
            conn.close()

        time.sleep(2)


_simulator_started = False


def start_simulator_once():
    global _simulator_started
    if not _simulator_started:
        _simulator_started = True
        threading.Thread(target=simulate_vehicles, daemon=True).start()


init_db()
start_simulator_once()


# ---------------- API FOR LIVE DATA ----------------

@app.route("/data")
def data():

    with db_lock:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM logs ORDER BY time DESC LIMIT 20")
        rows = cur.fetchall()
        conn.close()

    vehicles = []

    for r in rows:

        vehicle_id = r[0]
        lat = r[1]
        lon = r[2]
        status = r[3]

        risk = risk_score(lat, lon)

        # SMS ALERT TRIGGER
        if risk > 85:
            send_sms(vehicle_id, f"ALERT: Vehicle {vehicle_id} theft risk {risk}%")

        vehicles.append({
            "id": vehicle_id,
            "lat": lat,
            "lon": lon,
            "status": status,
            "risk": risk
        })

    return jsonify(vehicles)


# ---------------- RUN SERVER ----------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("DEBUG", "False") == "True")
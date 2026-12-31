import json
import os
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
import joblib
import numpy as np
import pandas as pd

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-development-secret")
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
MODEL_PATH = "model/car_price_model.joblib"
METRICS_PATH = "model/metrics.json"
FEATURES = ["year", "km_driven", "fuel", "transmission", "owner", "engine_cc", "seats"]
CATEGORICAL = ["fuel", "transmission", "owner"]

model = joblib.load(MODEL_PATH) if os.path.exists(MODEL_PATH) else None


def load_metrics():
    if os.path.exists(METRICS_PATH):
        with open(METRICS_PATH) as f:
            return json.load(f)
    return {"best_model": "Random Forest", "comparison": [], "feature_importances": []}

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("index"))
        return fn(*args, **kwargs)
    return wrapper

@app.route("/")
def index():
    return render_template("index.html", google_client_id=GOOGLE_CLIENT_ID,
                           user=session.get("user"))

@app.post("/auth/google")
def google_login():
    if not GOOGLE_CLIENT_ID:
        return jsonify({"ok": False, "message": "Google Client ID is not configured. Follow README setup."}), 400
    token = (request.json or {}).get("credential", "")
    if not token:
        return jsonify({"ok": False, "message": "Google credential is missing."}), 400
    try:
        info = id_token.verify_oauth2_token(token, google_requests.Request(), GOOGLE_CLIENT_ID)
        if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
            raise ValueError("Invalid token issuer")
        session["user"] = {
            "name": info.get("name", "Google User"),
            "email": info.get("email", ""),
            "picture": info.get("picture", "")
        }
        return jsonify({"ok": True, "name": session["user"]["name"]})
    except Exception:
        return jsonify({"ok": False, "message": "Google sign-in verification failed. Please try again."}), 401

@app.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})

@app.route("/predict", methods=["GET", "POST"])
@login_required
def predict():
    if request.method == "GET":
        return render_template(
            "predict.html",
            user=session["user"],
            metrics=load_metrics(),
            history=session.get("history", []),
        )
    try:
        payload = request.get_json(force=True)
        row = pd.DataFrame([{
            "year": int(payload["year"]),
            "km_driven": float(payload["km_driven"]),
            "fuel": payload["fuel"],
            "transmission": payload["transmission"],
            "owner": payload["owner"],
            "engine_cc": float(payload["engine_cc"]),
            "seats": int(payload["seats"])
        }], columns=FEATURES)
        estimate = float(model.predict(row)[0])
        estimate = max(0, estimate)
        formatted = "₹{:,.0f}".format(estimate)
        history = session.get("history", [])
        history.insert(0, {
            "year": int(payload["year"]),
            "fuel": payload["fuel"],
            "transmission": payload["transmission"],
            "km_driven": int(float(payload["km_driven"])),
            "price": formatted,
        })
        session["history"] = history[:5]
        return jsonify({
            "ok": True,
            "price": round(estimate),
            "formatted": formatted,
            "history": session["history"],
        })
    except Exception as exc:
        return jsonify({"ok": False, "message": "Please enter valid values for all fields."}), 400

@app.route("/dashboard")
@login_required
def dashboard():
    df = pd.read_csv("data/cars.csv")
    metrics = load_metrics()
    by_fuel = df.groupby("fuel")["selling_price"].mean().round().to_dict()
    by_year = df.groupby("year")["selling_price"].mean().round().sort_index().to_dict()
    stats = {
        "total_cars": len(df),
        "avg_price": "₹{:,.0f}".format(df["selling_price"].mean()),
        "best_model": metrics.get("best_model", "N/A"),
        "best_r2": max((m["r2"] for m in metrics.get("comparison", [])), default=0),
    }
    return render_template(
        "dashboard.html",
        user=session["user"],
        stats=stats,
        by_fuel=by_fuel,
        by_year=by_year,
        metrics=metrics,
    )


@app.route("/health")
def health():
    return jsonify({"status": "running", "model_loaded": model is not None})

if __name__ == "__main__":
    if model is None:
        raise RuntimeError("Model not found. Run: python train_model.py")
    app.run(debug=True, port=5001)

"""Train and compare regression models using the included demo dataset."""
import json
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

os.makedirs("model", exist_ok=True)
df = pd.read_csv("data/cars.csv")
features = ["year", "km_driven", "fuel", "transmission", "owner", "engine_cc", "seats"]
X, y = df[features], df["selling_price"]
cat = ["fuel", "transmission", "owner"]
num = [c for c in features if c not in cat]

preprocess = ColumnTransformer([
    ("categorical", OneHotEncoder(handle_unknown="ignore"), cat),
    ("numeric", "passthrough", num),
])

candidates = {
    "Linear Regression": LinearRegression(),
    "Random Forest": RandomForestRegressor(n_estimators=180, random_state=42, min_samples_leaf=2),
    "Gradient Boosting": GradientBoostingRegressor(random_state=42),
}

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

results = []
best_name, best_pipeline, best_r2 = None, None, float("-inf")

for name, regressor in candidates.items():
    pipe = Pipeline([("preprocess", preprocess), ("regressor", regressor)])
    pipe.fit(X_train, y_train)
    pred = pipe.predict(X_test)
    mae = float(mean_absolute_error(y_test, pred))
    rmse = float(np.sqrt(mean_squared_error(y_test, pred)))
    r2 = float(r2_score(y_test, pred))
    results.append({"name": name, "mae": round(mae), "rmse": round(rmse), "r2": round(r2, 3)})
    print(f"{name:20s} | MAE: ₹{mae:,.0f} | RMSE: ₹{rmse:,.0f} | R²: {r2:.3f}")
    if r2 > best_r2:
        best_r2 = r2
        best_name = name
        best_pipeline = pipe

joblib.dump(best_pipeline, "model/car_price_model.joblib")

# Extract top feature importances if supported by the winning model
feature_importances = []
reg = best_pipeline.named_steps["regressor"]
if hasattr(reg, "feature_importances_"):
    names = best_pipeline.named_steps["preprocess"].get_feature_names_out()
    pairs = sorted(zip(names, reg.feature_importances_), key=lambda x: x[1], reverse=True)[:6]
    feature_importances = [
        {"feature": n.replace("categorical__", "").replace("numeric__", ""), "importance": round(float(v) * 100, 1)}
        for n, v in pairs
    ]

metadata = {
    "best_model": best_name,
    "comparison": results,
    "feature_importances": feature_importances,
}
with open("model/metrics.json", "w") as f:
    json.dump(metadata, f, indent=2)

print(f"\nSaved best model ({best_name}) to model/car_price_model.joblib and metrics to model/metrics.json.")

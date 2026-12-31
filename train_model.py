"""Train a beginner-friendly regression model using the included demo dataset."""
import os
import numpy as np
import pandas as pd
import joblib
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score

os.makedirs("model", exist_ok=True)
df = pd.read_csv("data/cars.csv")
features = ["year", "km_driven", "fuel", "transmission", "owner", "engine_cc", "seats"]
X, y = df[features], df["selling_price"]
cat = ["fuel", "transmission", "owner"]
num = [c for c in features if c not in cat]
preprocess = ColumnTransformer([
    ("categorical", OneHotEncoder(handle_unknown="ignore"), cat),
    ("numeric", "passthrough", num)
])
pipeline = Pipeline([
    ("preprocess", preprocess),
    ("regressor", RandomForestRegressor(n_estimators=180, random_state=42, min_samples_leaf=2))
])
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
pipeline.fit(X_train, y_train)
pred = pipeline.predict(X_test)
print(f"Mean Absolute Error: ₹{mean_absolute_error(y_test, pred):,.0f}")
print(f"R² score: {r2_score(y_test, pred):.3f}")
joblib.dump(pipeline, "model/car_price_model.joblib")
print("Saved model/model file successfully.")

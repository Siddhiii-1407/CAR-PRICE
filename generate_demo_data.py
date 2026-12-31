"""Creates a synthetic teaching dataset. Replace it with a licensed real dataset for research."""
import numpy as np
import pandas as pd
rng = np.random.default_rng(42)
n = 1600
years = rng.integers(2005, 2025, n)
km = rng.integers(3000, 220000, n)
fuel = rng.choice(["Petrol", "Diesel", "CNG", "LPG"], n, p=[.55,.32,.10,.03])
trans = rng.choice(["Manual", "Automatic"], n, p=[.78,.22])
owner = rng.choice(["First Owner", "Second Owner", "Third Owner"], n, p=[.72,.23,.05])
engine = rng.choice([800, 1000, 1200, 1400, 1500, 1600, 1800, 2000], n)
seats = rng.choice([4,5,6,7], n, p=[.08,.70,.05,.17])
age = 2026 - years
fuel_bonus = pd.Series(fuel).map({"Petrol":0,"Diesel":65000,"CNG":-15000,"LPG":-25000}).to_numpy()
trans_bonus = np.where(trans=="Automatic", 55000, 0)
owner_penalty = pd.Series(owner).map({"First Owner":0,"Second Owner":-45000,"Third Owner":-85000}).to_numpy()
price = (220000 + engine*260 + (seats-5)*22000 + fuel_bonus + trans_bonus +
         owner_penalty - age*42000 - km*.75 + rng.normal(0,85000,n))
price = np.clip(price, 45000, 3200000).round().astype(int)
df = pd.DataFrame({"year":years,"km_driven":km,"fuel":fuel,"transmission":trans,
                   "owner":owner,"engine_cc":engine,"seats":seats,"selling_price":price})
df.to_csv("data/cars.csv", index=False)
print(f"Created data/cars.csv with {len(df)} demo rows.")

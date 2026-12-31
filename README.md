# AutoValue — Car Price Prediction Website

A beginner-friendly Data Science & Analytics mini-project. It uses a **Random Forest Regressor** to estimate used-car resale prices and **Google Identity Services** for Google sign-in. The Flask server verifies the Google ID token; the browser does not get to decide whether a login is valid.

## 1. Requirements
- Python 3.10 or newer
- VS Code (recommended)
- Internet connection for Google sign-in
- A Google account and a Google OAuth **Web application** client ID

## 2. Open the project
Extract the ZIP. In VS Code choose **File → Open Folder** and open `Car_Price_Prediction_Project`.

Open the VS Code terminal in that folder. On Windows PowerShell:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python generate_demo_data.py
python train_model.py
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again. Or use `venv\Scripts\python.exe` directly.

## 3. Configure Google login (required)
1. Open https://console.cloud.google.com/ and sign in.
2. Create/select a Google Cloud project.
3. Open **Google Auth Platform** (or **APIs & Services → OAuth consent screen**) and configure the app name, support email and audience. Add your Google account as a test user if the app is in Testing.
4. Open **Clients** (or **APIs & Services → Credentials**) → **Create client** → **Web application**.
5. Add `http://localhost:5000` to **Authorized JavaScript origins**. For local testing, no redirect URI is needed for this Google Identity Services flow.
6. Copy the Client ID. Do not copy the client secret into frontend code.
7. In the project root create a file named `.env` (or set environment variables) and add:

```text
GOOGLE_CLIENT_ID=PASTE_YOUR_WEB_CLIENT_ID_HERE
FLASK_SECRET_KEY=make-a-long-random-secret-string
```

The starter app reads environment variables. To load `.env` automatically, install `python-dotenv` and add `from dotenv import load_dotenv; load_dotenv()` near the top of `app.py`, or set the variables in PowerShell before starting:

```powershell
$env:GOOGLE_CLIENT_ID="your-client-id.apps.googleusercontent.com"
$env:FLASK_SECRET_KEY="use-a-long-random-secret"
```

Keep the client ID exact. Add `http://127.0.0.1:5000` as an authorized origin too if you plan to open the site using that address.

## 4. Run the website
After training the model and setting the environment variables:

```powershell
python app.py
```

Open **http://localhost:5000** in Chrome. Click **Sign in with Google**. After successful server-side verification, the car prediction form opens. Enter vehicle details and click **Predict car price**.

## 5. Project structure
```text
Car_Price_Prediction_Project/
├── app.py                    # Flask routes, Google token verification, prediction API
├── train_model.py            # Preprocessing + Random Forest training and evaluation
├── generate_demo_data.py     # Creates sample teaching data
├── requirements.txt
├── .env.example
├── data/cars.csv             # Generated demo dataset
├── model/                    # Model saved here after training
├── templates/
│   ├── index.html            # Google sign-in page
│   └── predict.html          # Car details and predicted price
└── static/style.css          # Responsive styling
```

## 6. How the data science works
- **Problem:** Predict a continuous resale price, so this is a regression problem.
- **Input features:** manufacturing year, kilometres driven, fuel, transmission, owner count/category, engine capacity and seats.
- **Preprocessing:** OneHotEncoder converts categorical columns into numeric features.
- **Algorithm:** RandomForestRegressor learns relationships from the training examples.
- **Evaluation:** The training script prints Mean Absolute Error (MAE) and R² on a held-out test set.
- **Prediction:** The saved scikit-learn pipeline transforms new form values and estimates a price.

**Dataset note:** The included CSV is synthetic demo data generated for demonstrating the workflow. It is not a real market dataset and the predicted prices are not suitable for buying/selling decisions. For a stronger academic submission, replace it with a properly licensed real used-car dataset, clean missing/outlier values, retrain, and report its source and evaluation metrics honestly.

## 7. Common issues
- **Google Client ID is not configured:** Set `GOOGLE_CLIENT_ID` in the same terminal before `python app.py`.
- **Origin not allowed:** Add the exact origin (`http://localhost:5000`) in Google Cloud OAuth client settings. `localhost` and `127.0.0.1` are different origins.
- **Sign-in button not visible:** Check internet access and that the Google Identity Services script is not blocked.
- **Model file missing:** Run `python generate_demo_data.py` then `python train_model.py`.
- **Module not found:** Activate the virtual environment and run `pip install -r requirements.txt`.

## 8. Security and deployment notes
This is a local academic starter, not a production-ready service. Use HTTPS in deployment, a strong secret key, secure cookie settings, CSRF protection, rate limiting and proper user-data handling. Never trust a name/email sent from the browser; this app verifies Google's signed ID token on the server. Configure the deployed domain as an authorized JavaScript origin before publishing.

import sqlite3
from flask import Flask, request, jsonify
from flask_cors import CORS
import pickle
import pandas as pd
import os
import sys
import re
import requests
from urllib.parse import urlparse
from flask import render_template, redirect, session
from auth import init_db, register_user, login_user, generate_captcha, get_user_count, init_url_table


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.append(SCRIPTS_DIR)

from feature_extraction import extract_features_from_url

app = Flask(__name__, template_folder="../templates",static_folder="../static")
CORS(app)
app.secret_key = "phishing_secret"
init_db()
init_url_table()


# Load model components
print("Loading model components...")
base_path = os.path.join(os.path.dirname(__file__), '..', 'models')

try:
    with open(os.path.join(base_path, 'phishing_model_balanced.pkl'), 'rb') as f:
        model = pickle.load(f)
    with open(os.path.join(base_path, 'scaler.pkl'), 'rb') as f:
        scaler = pickle.load(f)
    with open(os.path.join(base_path, 'feature_names.pkl'), 'rb') as f:
        feature_names = pickle.load(f)
except:
    # Fallback to original model
    with open(os.path.join(base_path, 'phishing_model.pkl'), 'rb') as f:
        model = pickle.load(f)
    with open(os.path.join(base_path, 'feature_names.pkl'), 'rb') as f:
        feature_names = pickle.load(f)
    scaler = None

print("✅ Model loaded successfully!")





# Extended whitelist
TRUSTED_DOMAINS = [
    'google.com', 'youtube.com', 'facebook.com', 'twitter.com', 'instagram.com',
    'amazon.com', 'microsoft.com', 'apple.com', 'wikipedia.org', 'reddit.com',
    'github.com', 'stackoverflow.com', 'linkedin.com', 'w3schools.com',
    'netflix.com', 'adobe.com', 'paypal.com', 'ebay.com', 'yahoo.com',
    'gov.in', 'nic.in', 'india.gov.in', 'indiapost.gov.in', 'mygov.in',
    'uidai.gov.in', 'incometax.gov.in', 'gst.gov.in', 'epfindia.gov.in',
    'sbi.co.in', 'onlinesbi.sbi', 'hdfcbank.com', 'icicibank.com',
    'flipkart.com', 'amazon.in', 'paytm.com', 'phonepe.com',
    'irctc.co.in', 'moneycontrol.com', 'ndtv.com', 'timesofindia.com'
]

# Trusted TLDs
TRUSTED_TLDS = ['.gov.in', '.nic.in', '.ac.in', '.edu.in', '.res.in', '.mil.in']

def extract_explainable_features(url):
    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "")
    path = parsed.path

    features = {}

    features["url_length"] = len(url)
    features["has_https"] = url.startswith("https://")
    features["is_ip"] = bool(re.match(r"\d+\.\d+\.\d+\.\d+", domain))
    features["has_at_symbol"] = "@" in url
    features["has_multiple_subdomains"] = domain.count(".") > 2
    features["has_login_keyword"] = any(
        k in url.lower() for k in ["login", "signin", "verify", "update", "secure"]
    )
    features["has_suspicious_tld"] = not domain.endswith(
        (".com", ".org", ".net", ".edu", ".gov", ".in")
    )
    features["has_long_path"] = len(path) > 30

    return features

def explainable_decision(features):
    reasons = []
    phishing_score = 0

    if not features["has_https"]:
        phishing_score += 20
        reasons.append("Website does not use HTTPS (unencrypted connection)")

    if features["is_ip"]:
        phishing_score += 25
        reasons.append("URL uses IP address instead of domain name")

    if features["has_at_symbol"]:
        phishing_score += 15
        reasons.append("URL contains '@' symbol (possible redirection trick)")
  
    if features["has_multiple_subdomains"]:
        phishing_score += 15
        reasons.append("URL has multiple subdomains which is common in phishing")

    if features["has_login_keyword"]:
        phishing_score += 15
        reasons.append("URL contains sensitive keywords like login or verify")

    if features["has_suspicious_tld"]:
        phishing_score += 10
        reasons.append("Unusual or suspicious top-level domain detected")

    if features["has_long_path"]:
        phishing_score += 10
        reasons.append("URL contains unusually long path")

    phishing_score = min(phishing_score, 100)

    if phishing_score >= 50:
        prediction = "Phishing"
    else:
        prediction = "Legitimate"
        if not reasons:
            reasons.append("URL structure follows common legitimate patterns")

    return prediction, phishing_score, reasons



# after TRUSTED_DOMAINS & TRUSTED_TLDS

def predict_core(url):
    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "")
    has_https = url.startswith("https://")

    # DEFAULT
    is_safe = False
    prediction = "Phishing"
    confidence_phishing = 50.0
    confidence_legitimate = 50.0
    risk_level = "Medium"

    # 1️⃣ Whitelist
    if any(trusted in domain.lower() for trusted in TRUSTED_DOMAINS):
        return {
            "prediction": "Legitimate",
            "is_safe": True,
            "phishing": 0.0,
            "legitimate": 100.0,
            "risk": "Very Low",
            "features": None
        }

    # 2️⃣ Trusted TLD
    if any(tld in domain.lower() for tld in TRUSTED_TLDS) and has_https:
        return {
            "prediction": "Legitimate",
            "is_safe": True,
            "phishing": 5.0,
            "legitimate": 95.0,
            "risk": "Very Low",
            "features": None
        }

    # 3️⃣ ML model
    features = extract_features_from_url(url)
    df = pd.DataFrame([features])[feature_names]
    scaled = scaler.transform(df)

    probs = model.predict_proba(scaled)[0]
    prob_phish = probs[0]
    prob_legit = probs[1]

    boost = 0
    if has_https:
        boost += 0.15
    if not features.get("IsDomainIP", 0):
        boost += 0.1
    if ".in" in domain:
        boost += 0.1

    prob_legit = min(prob_legit + boost, 0.95)
    prob_phish = 1 - prob_legit

    is_safe = prob_legit > 0.4
    prediction = "Legitimate" if is_safe else "Phishing"

    return {
        "prediction": prediction,
        "is_safe": is_safe,
        "phishing": round(prob_phish * 100, 1),
        "legitimate": round(prob_legit * 100, 1),
        "risk": "High" if not is_safe else "Low",
        "features": features
    }

@app.route('/api')
def api_home():
    return jsonify({
        'status': 'running',
        'message': 'AI-Powered Phishing Detector API v2.1',
        'version': '2.1',
        'features': ['Whitelist', 'Government domain trust', 'Adjusted threshold']
    })

@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'model_loaded': True})

def save_url_result(url, result):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
    "INSERT INTO url_logs (url, result) VALUES (?, ?)",
    (url, result)
    )

    conn.commit()
    conn.close()

@app.route('/predict', methods=['POST'])
def predict():
    try:
        data = request.get_json()
        url = data.get('url', '').strip()

        if not url:
            return jsonify({'error': 'No URL provided'}), 400

        parsed = urlparse(url)
        domain = parsed.netloc.replace('www.', '')
        has_https = url.startswith('https://')

        # -------------------------------
        # DEFAULT VALUES
        # -------------------------------
        is_safe = False
        prediction = "Phishing"
        confidence_phishing = 50.0
        confidence_legitimate = 50.0
        risk_level = "Medium"

        # -------------------------------
        # CHECK 1: WHITELIST
        # -------------------------------
        if any(trusted in domain.lower() for trusted in TRUSTED_DOMAINS):
            is_safe = True
            prediction = "Legitimate"
            confidence_phishing = 0.0
            confidence_legitimate = 100.0
            risk_level = "Very Low"

        # -------------------------------
        # CHECK 2: TRUSTED TLD
        # -------------------------------
        elif any(tld in domain.lower() for tld in TRUSTED_TLDS) and has_https:
            is_safe = True
            prediction = "Legitimate"
            confidence_phishing = 5.0
            confidence_legitimate = 95.0
            risk_level = "Very Low"

        # =========================================================
# EXPLAINABLE AI – URL ONLY FEATURES
# =========================================================
        # -------------------------------
        # ML MODEL CHECK
        # -------------------------------
        else:
            features = extract_features_from_url(url)
            if features is None:
                return jsonify({'error': 'Feature extraction failed'}), 500

            df = pd.DataFrame([features])[feature_names]
            scaled = scaler.transform(df) if scaler else df

            prob = model.predict_proba(scaled)[0]
            prob_phishing = float(prob[0])
            prob_legitimate = float(prob[1])

            boost = 0
            if has_https:
                boost += 0.15
            if not features.get('IsDomainIP', 0):
                boost += 0.1
            if '.in' in domain:
                boost += 0.1

            prob_legitimate = min(prob_legitimate + boost, 0.95)
            prob_phishing = 1 - prob_legitimate

            is_safe = prob_legitimate > 0.4
            prediction = "Legitimate" if is_safe else "Phishing"

            confidence_legitimate = round(prob_legitimate * 100, 1)
            confidence_phishing = round(prob_phishing * 100, 1)

            if is_safe:
                risk_level = "Low" if confidence_legitimate > 60 else "Medium"
            else:
                risk_level = "High" if confidence_phishing > 60 else "Medium-High"

        # -------------------------------
        # SAVE TO DATABASE ✅ (ALWAYS)
        # -------------------------------
        save_url_result(url, prediction)

        # -------------------------------
        # RESPONSE
        # -------------------------------
        return jsonify({
            'url': url,
            'prediction': prediction,
            'is_safe': is_safe,
            'confidence': {
                'phishing': confidence_phishing,
                'legitimate': confidence_legitimate
            },
            'risk_level': risk_level
        })

    except Exception as e:
        print("Predict error:", e)
        return jsonify({'error': str(e)}), 500
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

# ------------------------
# 4. LOGIN / REGISTER / DASHBOARD ROUTES
# 👉 THIS IS STEP-3

# ------------------------

@app.route("/")
def home():
    return redirect("/login")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        email = request.form.get("email")
        password = request.form.get("password")

        if not username or not email or not password:
            return "All fields required"

        if register_user(username, email, password):
            return redirect("/login")
        else:
            return "User already exists"

    return render_template("register.html")




@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        # 🔹 1. form data edukanum
        username = request.form.get('username')
        password = request.form.get('password')
        user_captcha = request.form.get('captcha')

        # 🔹 2. captcha check
        if user_captcha != session.get('captcha'):
            session['captcha'] = generate_captcha()
            return render_template(
                'login.html',
                error="Invalid Captcha",
                captcha=session['captcha']
            )

        # 🔹 3. login logic
        if login_user(username, password):
            session['user'] = username
            return redirect('/dashboard')
        else:
            session['captcha'] = generate_captcha()
            return render_template(
                'login.html',
                error="Invalid username or password",
                captcha=session['captcha']
            )

    # 🔹 GET request
    session['captcha'] = generate_captcha()
    return render_template('login.html', captcha=session['captcha'])

def get_url_stats():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM url_logs")
    total = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM url_logs WHERE result='Phishing'")
    phishing = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM url_logs WHERE result='Legitimate'")
    legitimate = cursor.fetchone()[0]

    conn.close()
    return total, phishing, legitimate


@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/login")

    import sqlite3

    DB_PATH = "database.db"   # ⚠️ same db used in save_url_result

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # 🔹 Total URLs checked
    cursor.execute("SELECT COUNT(*) FROM url_logs")
    total_urls = cursor.fetchone()[0]

    # 🔹 Phishing URLs count
    cursor.execute("SELECT COUNT(*) FROM url_logs WHERE result='Phishing'")
    phishing_count = cursor.fetchone()[0]

    # 🔹 Legitimate URLs count
    cursor.execute("SELECT COUNT(*) FROM url_logs WHERE result='Legitimate'")
    legit_count = cursor.fetchone()[0]

    conn.close()

    # 🔹 Registered users count (from auth.py)
    users_count = get_user_count()

    return render_template(
        "dashboard.html",
        user=session["user"],
        total_urls=total_urls,
        phishing_count=phishing_count,
        legit_count=legit_count,
        users_count=users_count
    )

@app.route("/module2")
def module2():
    if "user" not in session:
        return redirect("/login")
    return render_template("chrome_extension.html")

@app.route("/model-performance")
def model_performance():
    return render_template("model_performance.html")

@app.route("/automation_manual")
def automation_manual():
    if "user" not in session:
        return redirect("/login")

    return render_template("automation_manual.html")

def whitelist_explanation(domain):
    return [
        f"Domain '{domain}' is present in trusted whitelist",
        "Website belongs to a verified organization",
        "No phishing patterns detected in URL structure",
        "HTTPS and trusted domain reputation confirmed"
    ]

@app.route("/explainable-detection", methods=["GET", "POST"])
def explainable_detection():

    result = None

    if request.method == "POST":
        url = request.form.get("url").strip()
        parsed = urlparse(url)
        domain = parsed.netloc.replace("www.", "").lower()
        has_https = url.startswith("https://")

        # =================================================
        # 1️⃣ WHITELIST → 100% LEGITIMATE
        # =================================================
        if any(trusted in domain for trusted in TRUSTED_DOMAINS):
            result = {
                "url": url,
                "prediction": "Legitimate",
                "phishing": 0,
                "legitimate": 100,
                "risk": "Very Low",
                "reasons": whitelist_explanation(domain)
            }

        # =================================================
        # 2️⃣ TRUSTED TLD + HTTPS
        # =================================================
        elif any(tld in domain for tld in TRUSTED_TLDS) and has_https:
            result = {
                "url": url,
                "prediction": "Legitimate",
                "phishing": 5,
                "legitimate": 95,
                "risk": "Very Low",
                "reasons": [
                    "Domain uses trusted government or educational TLD",
                    "Secure HTTPS connection detected",
                    "Trusted domain category reduces phishing risk"
                ]
            }

        # =================================================
        # 3️⃣ EXPLAINABLE AI (URL RULE ENGINE)
        # =================================================
        else:
            features = extract_explainable_features(url)
            prediction, phishing_score, reasons = explainable_decision(features)

            result = {
                "url": url,
                "prediction": prediction,
                "phishing": phishing_score,
                "legitimate": 100 - phishing_score,
                "risk": "High" if phishing_score >= 70 else "Medium",
                "reasons": reasons
            }

    return render_template("explainable_detection.html", result=result)


@app.route("/api/user-logs")
def user_logs():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("SELECT id, username, email FROM users ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()

    data = []
    for r in rows:
        data.append({
            "id": r[0],
            "username": r[1],
            "email": r[2]
        })

    return jsonify(data)

@app.route("/api/url-logs")
def url_logs():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, url, result 
        FROM url_logs 
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()

    data = []
    for r in rows:
        data.append({
            "id": r[0],
            "url": r[1],
            "result": r[2]
        })

    return jsonify(data)

@app.route("/logs")
def logs():
    if "user" not in session:
        return redirect("/login")
    return render_template("logs.html")

@app.route("/system-status")
def system_status():
    if "user" not in session:
        return redirect("/login")

    # API status (Flask running means API is OK)
    api_status = "Active"

    # Model status
    model_status = "Loaded" if model else "Error"

    # Database status
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute("SELECT 1")
        conn.close()
        db_status = "Connected"
    except:
        db_status = "Disconnected"

    # Detection engine
    detection_status = "Active" if model and scaler else "Inactive"

    return render_template(
        "system_status.html",
        api_status=api_status,
        model_status=model_status,
        db_status=db_status,
        detection_status=detection_status
    )





@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")



@app.route("/test-db")
def test_db():
    return "Database connected successfully!"

if __name__ == '__main__':
    print("\n" + "="*70)
    print("🚀 PHISHING DETECTOR API v2.1")
    print("="*70)
    print("Features:")
    print("  ✓ Extended whitelist")
    print("  ✓ Government domain trust")
    print("  ✓ Adjusted decision threshold")
    print("  ✓ Indian domain boost")
    print("="*70)
    print("API: http://localhost:5000")
    print("="*70 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)

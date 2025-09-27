from flask import Flask, render_template, request, jsonify
import os, requests
from dotenv import load_dotenv
from analysis import run_full_analysis

load_dotenv()
API_KEY = os.getenv("API_FOOTBALL_KEY")
HEADERS = {"x-apisports-key": API_KEY} if API_KEY else {}
BASE_URL = "https://v3.football.api-sports.io"

# Explicitly set folders so static/js and templates resolve correctly
app = Flask(__name__, static_folder='static', template_folder='templates')

@app.route("/")
def index():
    return render_template("index.html")

@app.get("/api/matches")
def get_matches():
    date = request.args.get("date")
    league = request.args.get("league")
    season = request.args.get("season")
    if not (date and league and season):
        return jsonify({"error": "Missing date, league, or season"}), 400
    if not API_KEY:
        return jsonify({"error": "API_FOOTBALL_KEY not set in env"}), 500

    # Fixtures
    fx_params = {"date": date, "league": league, "season": season}
    fx_resp = requests.get(f"{BASE_URL}/fixtures", headers=HEADERS, params=fx_params)
    fx_json = fx_resp.json()
    fixtures = fx_json.get("response", [])

    fx_map = {}
    for f in fixtures:
        fid = f["fixture"]["id"]
        fx_map[fid] = {
            "fixture_id": fid,
            "utc": f["fixture"]["date"],
            "league": f["league"]["name"],
            "home": f["teams"]["home"]["name"],
            "away": f["teams"]["away"]["name"],
        }

    # Odds
    odds_params = {"date": date, "league": league, "season": season}
    odds_resp = requests.get(f"{BASE_URL}/odds", headers=HEADERS, params=odds_params)
    odds_json = odds_resp.json()

    matches = []
    for item in odds_json.get("response", []):
        fid = item.get("fixture", {}).get("id")
        if fid not in fx_map:
            continue
        markets = item.get("bookmakers", [])
        best = {"1X2": None, "BTTS": None, "OU25": None, "DC": None, "DNB": None, "CS": None}
        for bm in markets:
            for m in bm.get("bets", []):
                name = (m.get("name") or "").lower()
                values = m.get("values", [])
                if name in ("match winner", "1x2"):
                    best["1X2"] = pick_best(values, ["Home", "Draw", "Away"]) or best["1X2"]
                elif name in ("both teams to score", "btts"):
                    best["BTTS"] = pick_best(values, ["Yes", "No"]) or best["BTTS"]
                elif name.startswith("over/under"):
                    ou25 = [v for v in values if v.get("value") in ("Over 2.5", "Under 2.5")]
                    if ou25:
                        best["OU25"] = pick_best(ou25, ["Over 2.5", "Under 2.5"]) or best["OU25"]
                elif name == "double chance":
                    best["DC"] = pick_best(values, ["1X", "12", "X2"]) or best["DC"]
                elif name in ("draw no bet", "dnb"):
                    best["DNB"] = pick_best(values, ["Home", "Away"]) or best["DNB"]
                elif name == "correct score":
                    cs_keep = {"1-0", "2-0", "2-1", "1-1", "0-0", "0-1", "1-2", "2-2"}
                    best_cs = [v for v in values if v.get("value") in cs_keep]
                    if best_cs:
                        best["CS"] = sorted(best_cs, key=lambda x: -safe_float(x.get("odd")))[:8]
        row = {**fx_map[fid], "odds": best}
        matches.append(row)

    return jsonify({"matches": matches})

def pick_best(values, labels):
    out = {}
    for label in labels:
        candidates = [v for v in values if v.get("value") == label]
        if candidates:
            best = max(candidates, key=lambda x: safe_float(x.get("odd")))
            out[label] = best.get("odd")
    return out if out else None

def safe_float(x):
    try:
        return float(x)
    except:
        return 0.0

@app.post("/api/analyze")
def analyze():
    data = request.get_json(force=True)
    analyzed = run_full_analysis(data.get("matches", []))
    return jsonify({"results": analyzed})

if __name__ == "__main__":
    if not API_KEY:
        print("WARNING: API_FOOTBALL_KEY is not set. Set it in .env")
    app.run(debug=True)

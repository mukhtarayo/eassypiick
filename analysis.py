\
import math

EDGE_THRESHOLD = 0.0489  # 4.89%

WEAK_LEAGUE_KEYWORDS = ["friendly", "u19", "u20", "reserve", "youth", "amateur"]

def to_prob(odd):
    try:
        o = float(odd)
        return 1.0/o if o > 0 else 0.0
    except:
        return 0.0

def market_probs_1x2(odds_1x2):
    if not odds_1x2:
        return None
    pH, pD, pA = to_prob(odds_1x2.get("Home")), to_prob(odds_1x2.get("Draw")), to_prob(odds_1x2.get("Away"))
    s = pH + pD + pA
    if s <= 0:
        return None
    return {"H": pH/s, "D": pD/s, "A": pA/s}

def factor_probs_proxy(market):
    # Start from market; apply heuristics for home-bias & reverse-upset trap
    if not market:
        return None
    p = market.copy()
    flags = {}
    # Home bias: heavy favorite at home with decent away share
    if p["H"] > 0.55 and p["A"] >= 0.22:
        p["H"] *= 0.96
        p["A"] *= 1.04
        flags["home_bias"] = True
    else:
        flags["home_bias"] = False
    # Reverse-upset trap: strong home fav but away in 0.28..0.38 band
    flags["reverse_upset_trap"] = bool(p["H"] >= 0.55 and 0.28 <= p["A"] <= 0.38)
    # Renormalize
    s = p["H"] + p["D"] + p["A"]
    p = {"H": p["H"]/s, "D": p["D"]/s, "A": p["A"]/s}
    return p, flags

# ---------- Poisson goal model utilities ----------
def solve_mu_from_over25(prob_over):
    # P(N>=3) = 1 - e^-mu * (1 + mu + mu^2/2)
    if prob_over <= 0 or prob_over >= 1:
        return 2.6  # fallback
    lo, hi = 0.4, 5.0
    for _ in range(50):
        mid = (lo+hi)/2
        p_under = math.exp(-mid) * (1 + mid + (mid*mid)/2)
        p_over = 1 - p_under
        if p_over < prob_over:
            lo = mid
        else:
            hi = mid
    return (lo+hi)/2

def split_mu_to_lambdas(mu, pH, pA):
    # Share μ toward the side more likely to win (bounded shift)
    # share = 0.5 + k*(pH - pA), clamp to [0.35, 0.65]
    k = 0.30
    share = max(0.35, min(0.65, 0.5 + k*(pH - pA)))
    lamH = mu * share
    lamA = mu * (1 - share)
    return lamH, lamA

def poisson_p(n, lam):
    # Poisson(n; lam)
    if lam <= 0: return 1.0 if n==0 else 0.0
    return math.exp(-lam) * (lam**n) / math.factorial(n)

def score_matrix(lamH, lamA, max_goals=7):
    probs = []
    for h in range(max_goals+1):
        ph = poisson_p(h, lamH)
        row = []
        for a in range(max_goals+1):
            pa = poisson_p(a, lamA)
            row.append(ph*pa)
        probs.append(row)
    # normalize (tail leftover)
    s = sum(sum(r) for r in probs)
    if s > 0:
        for h in range(len(probs)):
            for a in range(len(probs[0])):
                probs[h][a] /= s
    return probs

def prob_btts(lamH, lamA):
    # 1 - P(H=0) - P(A=0) + P(H=0 & A=0)
    pH0 = poisson_p(0, lamH)
    pA0 = poisson_p(0, lamA)
    return 1 - pH0 - pA0 + (pH0*pA0)

def prob_over25(mu):
    # P(N>=3) for N~Poisson(mu)
    p_under = math.exp(-mu) * (1 + mu + (mu*mu)/2)
    return 1 - p_under

def top_correct_scores(probs, k=8):
    rows = len(probs); cols = len(probs[0])
    flat = []
    for h in range(rows):
        for a in range(cols):
            flat.append((f"{h}-{a}", probs[h][a]))
    flat.sort(key=lambda x: -x[1])
    return flat[:k]

def market_implied_prob_from_odds_dict(odds_dict, keys):
    if not odds_dict: return {}
    out = {}
    for k in keys:
        v = to_prob(odds_dict.get(k))
        out[k] = v
    s = sum(out.values()) or 1.0
    return {k: out[k]/s for k in out}

# ---------- Derived markets from 1X2 probs ----------
def derived_dc_dnb(mp, fp):
    out = {}
    if not (mp and fp): return out
    def dc(p): return {'1X': p['H'] + p['D'], '12': p['H'] + p['A'], 'X2': p['D'] + p['A']}
    mdc = dc(mp); fdc = dc(fp)
    denom_m = (mp['H'] + mp['A']) or 1.0
    denom_f = (fp['H'] + fp['A']) or 1.0
    mdnb = {'Home': mp['H']/denom_m, 'Away': mp['A']/denom_m}
    fdnb = {'Home': fp['H']/denom_f, 'Away': fp['A']/denom_f}
    out['DC_market'] = mdc; out['DC_factor'] = fdc; out['DC_edge'] = {k: fdc[k]-mdc[k] for k in mdc}
    out['DNB_market'] = mdnb; out['DNB_factor'] = fdnb; out['DNB_edge'] = {k: fdnb[k]-mdnb[k] for k in mdnb}
    out['DC_pick'] = max(fdc, key=fdc.get); out['DNB_pick'] = max(fdnb, key=fdnb.get)
    return out

# ---------- Case picking ----------
def pick_case(market_prob, factor_prob, flags):
    same_pick = max(market_prob, key=market_prob.get) == max(factor_prob, key=factor_prob.get)
    # If we have any Case-3 critical flags, treat as Case 2 (Market <> Factors) for safety
    crit = flags.get("reverse_upset_trap") or flags.get("weak_league") or flags.get("derby_flag")
    if same_pick and not crit:
        return 1
    return 2

def analyze_one(m):
    league = m.get("league") or ""
    odds = (m.get("odds") or {})
    oneX2 = odds.get("1X2")

    # Market & factor (winner mode)
    mp = market_probs_1x2(oneX2)
    if not mp:
        return {
            "fixture_id": m.get("fixture_id"),
            "status": "no-odds",
            "league": league, "utc": m.get("utc"),
            "home": m.get("home"), "away": m.get("away"),
            "reason": "No 1X2 odds available for this fixture"
        }

    fp, flag_info = factor_probs_proxy(mp)

    # ---- Case 3 checklist (best-effort) ----
    tags = []

    # 1) Home/Away bias already handled; tag if triggered
    if flag_info.get("home_bias"): tags.append("Home bias")

    # 4) Reverse upset trap
    if flag_info.get("reverse_upset_trap"): tags.append("Reverse upset trap")

    # 5) Weak/unreliable league
    weak = any(k in league.lower() for k in WEAK_LEAGUE_KEYWORDS)
    if weak: 
        flag_info["weak_league"] = True
        tags.append("Weak/Unreliable league")

    # 6) Overvalued home fav (market H very high, factor nudges down)
    if mp["H"] >= 0.60 and fp["H"] < mp["H"]:
        tags.append("Overvalued home favourite")

    # 7) Market=Factor but home < fair (interpret as factor < market for Home)
    if max(mp, key=mp.get) == "H" and max(fp, key=fp.get) == "H" and fp["H"] < mp["H"]:
        tags.append("Home below fair vs market")

    # 3,8,9,10,11 can't be reliably inferred from API odds alone. Leave placeholders off by default.
    # (We can accept optional metadata in future to flip them on.)

    # Derived markets DC/DNB from winner probabilities
    derived = derived_dc_dnb(mp, fp)

    # ---- Poisson for BTTS / O-U / CS ----
    ou25_odds = odds.get("OU25") or {}
    btts_odds = odds.get("BTTS") or {}

    # estimate mu from market O/U 2.5 (if available)
    market_over = None
    if "Over 2.5" in ou25_odds and "Under 2.5" in ou25_odds:
        imp = market_implied_prob_from_odds_dict(ou25_odds, ["Over 2.5","Under 2.5"])
        market_over = imp.get("Over 2.5")
    mu = solve_mu_from_over25(market_over) if market_over is not None else 2.6
    lamH, lamA = split_mu_to_lambdas(mu, fp["H"], fp["A"])  # bias share by factor (our model)

    # Poisson-derived market (factor) probabilities
    p_btts_model = prob_btts(lamH, lamA)
    p_over25_model = prob_over25(mu)
    sm = score_matrix(lamH, lamA, max_goals=7)
    top_cs = top_correct_scores(sm, k=8)

    # Market implied for BTTS and OU if available
    market_btts = None
    if "Yes" in (btts_odds or {}) and "No" in (btts_odds or {}):
        mi = market_implied_prob_from_odds_dict(btts_odds, ["Yes","No"])
        market_btts = mi.get("Yes")
    market_ou = market_over  # already computed

    # Edges for BTTS/OU
    btts_edge = (p_btts_model - market_btts) if market_btts is not None else None
    ou_edge = (p_over25_model - market_ou) if market_ou is not None else None

    # Winner picks and edge
    market_pick = max(mp, key=mp.get)
    factor_pick = max(fp, key=fp.get)
    edge_main = fp[factor_pick] - mp[factor_pick]
    case = pick_case(mp, fp, flag_info)

    entry = {
        "league": league, "utc": m.get("utc"),
        "home": m.get("home"), "away": m.get("away"),
        "market_pick": market_pick, "factor_pick": factor_pick,
        "reason": ", ".join(tags) or "—",
        "favoured": m.get("home") if factor_pick == "H" else (m.get("away") if factor_pick == "A" else "Draw"),
        "factor_confidence": round(fp[factor_pick]*100,1),
        "flag_threshold": EDGE_THRESHOLD*100,
        "edge_margin": round(edge_main*100,2),
        "case": case,
        "winner_mode": {"H": round(fp["H"]*100,1), "D": round(fp["D"]*100,1), "A": round(fp["A"]*100,1)},
        "value_mode": {"H": round(mp["H"]*100,1), "D": round(mp["D"]*100,1), "A": round(mp["A"]*100,1)},
        "tags": tags,

        # DC / DNB blocks
        "dc_market": {k: round(v*100,1) for k,v in (derived.get("DC_market") or {}).items()},
        "dc_factor": {k: round(v*100,1) for k,v in (derived.get("DC_factor") or {}).items()},
        "dc_edge":   {k: round(v*100,2) for k,v in (derived.get("DC_edge") or {}).items()},
        "dc_pick": derived.get("DC_pick"),
        "dnb_market": {k: round(v*100,1) for k,v in (derived.get("DNB_market") or {}).items()},
        "dnb_factor": {k: round(v*100,1) for k,v in (derived.get("DNB_factor") or {}).items()},
        "dnb_edge":   {k: round(v*100,2) for k,v in (derived.get("DNB_edge") or {}).items()},
        "dnb_pick": derived.get("DNB_pick"),

        # BTTS / OU / CS
        "btts_market_yes": round(market_btts*100,1) if market_btts is not None else None,
        "btts_factor_yes": round(p_btts_model*100,1),
        "btts_edge": round((btts_edge*100),2) if btts_edge is not None else None,
        "ou25_market_over": round(market_ou*100,1) if market_ou is not None else None,
        "ou25_factor_over": round(p_over25_model*100,1),
        "ou25_edge": round((ou_edge*100),2) if ou_edge is not None else None,
        "cs_top": [{"score": s, "prob": round(p*100,2)} for s,p in top_cs]
    }

    entry["final_pick"] = "PICK" if ((case in (1,2)) and (edge_main >= EDGE_THRESHOLD)) else ("FLAG" if edge_main < EDGE_THRESHOLD else "SKIP")
    return entry

def run_full_analysis(matches):
    results = []
    for m in matches:
        results.append(analyze_one(m))
    return results

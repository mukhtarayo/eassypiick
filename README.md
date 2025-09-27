# Easepick v4 – Poisson + Full Markets

- Adds Poisson model for BTTS, O/U 2.5, Correct Score
- Keeps DC/DNB derived from winner probabilities
- Case-3 checklist heuristics (home bias, reverse upset, weak leagues, overvalued home, home below fair)

Run:
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # add API_FOOTBALL_KEY
python app.py
```

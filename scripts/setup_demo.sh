#!/usr/bin/env bash
# One command from a fresh checkout to a working demo.   bash scripts/setup_demo.sh
set -e
cd "$(dirname "$0")/.."
pip install -r requirements.txt
python scripts/generate_data.py --out data/synthetic
python scripts/init_db.py --reset --reference data/synthetic/data --demo
python scripts/run_matching.py --show 0
python scripts/run_analysis.py --show 0
pytest -q
echo
echo "Ready. Start the app with:  streamlit run app/main.py"
echo "Sign in as investigator1 / supervisor1 / admin, password Demo@12345 (demo only)."

.venv: requirements.txt
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt && touch .venv
run: .venv
	set -a; . ./.env; set +a; .venv/bin/python src/run.py

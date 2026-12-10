Pingpal code share
==================

1. Copy env.example to .env and adjust if needed
2. Create a virtualenv and install deps:
     python3 -m venv .venv
     source .venv/bin/activate
     pip install -r requirements.txt
3. Make sure Ollama is running locally (default AI)
4. Start the app:
     python3 run.py
5. Open http://localhost:5000

Note: .env, local databases, and virtualenv were intentionally not included.

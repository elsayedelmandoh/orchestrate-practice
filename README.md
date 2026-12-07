# Orchestrate Agent

24-hour hackathon agent. Built for HackerRank Orchestrate December '26.

## Setup

1. Python 3.11+ installed.
2. Create a virtual environment and install dependencies:

   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in your keys. Never commit `.env`.

## Run

```
python src/main.py
```

Output is written to `output/`. Logs are written to `logs/`.

## Secrets

All keys come from environment variables (see `.env.example`). No keys are hardcoded anywhere in the code.

## Determinism

The agent runs with a fixed random seed and temperature 0 where the model supports it, so the same input gives the same output.

## Project layout

- `src/main.py` - entry point
- `src/agent.py` - the agent loop (reasoning + tool calls)
- `src/tools.py` - tools the agent can call
- `output/` - the agent's output file (this is a submission artifact)
- `logs/` - run logs

## Author

Elsayed Elmandoh - NLP/LLM Engineer - [elsayedelmandoh.github.io](https://elsayedelmandoh.github.io/)

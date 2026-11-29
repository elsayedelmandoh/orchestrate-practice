"""Entry point. Loads env, sets seed, runs the agent, writes the output file."""
import logging
import os
import random
from pathlib import Path

from dotenv import load_dotenv

from agent import Agent

SEED = 42
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


def main() -> None:
    load_dotenv()
    random.seed(SEED)
    LOGS_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=LOGS_DIR / "run.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if not os.getenv("OPENAI_API_KEY") and not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("No API key found. Fill .env first (see .env.example).")

    task = "TODO: paste the challenge task here"
    agent = Agent(task=task)
    result = agent.run()

    OUTPUT_DIR.mkdir(exist_ok=True)
    out_file = OUTPUT_DIR / "result.txt"
    out_file.write_text(result, encoding="utf-8")
    logging.info("wrote %s", out_file)
    print(f"done -> {out_file}")


if __name__ == "__main__":
    main()

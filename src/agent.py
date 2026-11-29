"""The agent: a small reasoning loop that can call tools. Replace with the real build."""
from tools import TOOLS


class Agent:
    def __init__(self, task: str) -> None:
        self.task = task

    def run(self) -> str:
        # TODO: real model calls go here. Keep temperature 0 for determinism.
        # Tools available to the agent:
        for tool in TOOLS:
            print(f"tool ready: {tool.__name__}")
        return "TODO: agent output"

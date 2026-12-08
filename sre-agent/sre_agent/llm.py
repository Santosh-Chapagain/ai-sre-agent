"""The one place where we create the AI model ("the brain") that every agent uses.

All agents ask get_llm() for their model, so switching to another model or provider
(e.g. OpenAI for the final comparison runs) only changes this file.

Try it:   uv run python -m sre_agent.llm
"""

import time

from langchain_ollama import ChatOllama

from sre_agent.config import AGENT_MODEL, OLLAMA_BASE_URL


def get_llm() -> ChatOllama:
    return ChatOllama(
        model=AGENT_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0,    # 0 = always pick the most likely answer: same question, same answer
        num_ctx=16384,    # how much text the model can read at once (tool results add up fast)
        num_predict=1024, # max length of one reply. Small models can get stuck repeating
                          # themselves; without a limit one reply can run for minutes
    )


if __name__ == "__main__":
    question = (
        "You are an SRE. The orders service has 45% errors, and its calls to payments end in "
        "timeout, but payments itself reports 0% errors and normal speed. In two sentences: "
        "which service is most likely the cause, and why?"
    )
    started = time.perf_counter()
    answer = get_llm().invoke(question)
    print(f"Model: {AGENT_MODEL}  ({time.perf_counter() - started:.1f} s)\n")
    print(answer.content)

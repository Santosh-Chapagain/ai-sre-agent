"""Knowledge MCP server: "what does the runbook say, and have we seen this before?"

Read-only RAG tools over the knowledge base (pgvector, database "knowledge"):
runbooks (loaded by sre-knowledge-load) and past incidents (saved by sre-agent's memory.py).

Run on your machine:   uv run sre-mcp-knowledge      (listens on http://127.0.0.1:8104/mcp)
"""

from mcp.server import MCPServer

from sre_mcp import knowledge, serve
from sre_mcp.config import KNOWLEDGE_PORT

MIN_SCORE = 0.55   # below this a chunk is not about the question (the cake test scored 0.38)

mcp = MCPServer(
    "shoplite-knowledge",
    instructions="Read-only search in the team's runbooks and past incidents. "
                 "Describe the symptoms in plain words, e.g. 'orders 500 errors after a deploy'.",
)


@mcp.tool()
def search_runbooks(question: str) -> str:
    """Find the runbook sections that fit a problem: what it means, possible causes, how to tell
    them apart, safe first aid. Runbooks are general guidance; the live evidence decides."""
    found = []
    for doc, score in knowledge.search_runbooks(question):
        if score >= MIN_SCORE:
            where = f"{doc.metadata.get('title')} / {doc.metadata.get('section', 'intro')}"
            found.append(f"[score {score:.2f}] {where}\n{doc.page_content}")
    return "\n\n".join(found) or "No runbook fits this question."


@mcp.tool()
def search_past_incidents(question: str) -> str:
    """Find earlier incidents similar to this one: what was found, which fix was used, how it ended.
    A past incident is a hint, not proof: this time the cause can be different."""
    found = []
    for doc, score in knowledge.search_past_incidents(question):
        if score >= MIN_SCORE:
            info = doc.metadata
            found.append(f"[score {score:.2f}] {info['case_id']}: fix={info['fix_action']}, "
                         f"outcome={info['outcome']}\n{doc.page_content}")
    return "\n\n".join(found) or "No similar past incident."


def main():
    serve.run(mcp, KNOWLEDGE_PORT)

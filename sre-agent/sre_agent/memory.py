"""Memory book: every finished case is saved as one document in pgvector (collection "incidents").
Later the librarian searches it for similar past incidents, just like the runbooks."""

from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_postgres import PGVector

from sre_agent.config import KNOWLEDGE_DB_URL, OLLAMA_BASE_URL


def outcome_of(state, failed=False):
    """One word for how the case ended."""
    if failed:
        return "failed"
    if not state.get("alert_active", True):
        return "alert gone"
    if state.get("fix_action", "none") == "none":
        return "no safe fix"
    if not state.get("approved"):
        return "not approved"
    return "fixed" if state.get("fixed") else "not fixed"


def save_incident(case_id, alert, state, failed=False):
    """Embed the case (alert + chief's report) and store it. Same case_id again = update."""
    store = PGVector(OllamaEmbeddings(model="nomic-embed-text", base_url=OLLAMA_BASE_URL),
                     collection_name="incidents", connection=KNOWLEDGE_DB_URL)
    incident = Document(
        page_content=f"Alert: {alert}\n{state.get('diagnosis', '')}",
        metadata={
            "case_id": case_id,
            "focus_service": state.get("focus_service"),
            "fix_action": state.get("fix_action"),
            "outcome": outcome_of(state, failed),
        },
    )
    store.add_documents([incident], ids=[case_id])

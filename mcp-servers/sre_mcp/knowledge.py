"""Basic RAG over the runbooks: load -> split -> embed -> store in pgvector -> search.

Commands (from mcp-servers/):
    uv run sre-knowledge-load                        load (or reload) all runbooks
    uv run sre-knowledge-search "your question"      show the best chunks with their scores
"""

import sys
from pathlib import Path

from langchain_ollama import OllamaEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from sre_mcp.config import EMBED_MODEL, KNOWLEDGE_DB_URL, OLLAMA_URL, RUNBOOKS_DIR

# Embedding model: turns a text into 768 numbers (its "meaning fingerprint"). Runs in Ollama, free.
embeddings = OllamaEmbeddings(model=EMBED_MODEL, base_url=OLLAMA_URL)


def load_runbooks():
    # 1. LOAD: read every runbook file
    texts = [path.read_text(encoding="utf-8") for path in sorted(Path(RUNBOOKS_DIR).glob("*.md"))]

    # 2. SPLIT: first at the headings (# title, ## section), then cut sections that are too long
    by_heading = MarkdownHeaderTextSplitter([("#", "title"), ("##", "section")])
    recursive = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)
    chunks = recursive.split_documents([doc for text in texts for doc in by_heading.split_text(text)])

    # 3 + 4. EMBED every chunk and STORE it in pgvector (the old runbooks are deleted first)
    PGVector.from_documents(chunks, embeddings, collection_name="runbooks",
                            connection=KNOWLEDGE_DB_URL, pre_delete_collection=True)
    return chunks


def search_runbooks(question, k=3):
    # 5. SEARCH: embed the question, return the k closest chunks with a score (1.0 = same meaning)
    store = PGVector(embeddings, collection_name="runbooks", connection=KNOWLEDGE_DB_URL)
    return store.similarity_search_with_relevance_scores(question, k=k)


def search_past_incidents(question, k=3):
    # Same search, other shelf: finished cases saved by sre-agent's memory.py (collection "incidents")
    store = PGVector(embeddings, collection_name="incidents", connection=KNOWLEDGE_DB_URL)
    return store.similarity_search_with_relevance_scores(question, k=k)


def load_command():
    chunks = load_runbooks()
    print(f"Loaded {len(chunks)} chunks into pgvector")


def search_command():
    question = " ".join(sys.argv[1:]) or "errors started right after a new version was deployed"
    print(f"Question: {question}\n")
    for doc, score in search_runbooks(question):
        print(f"score {score:.3f}  {doc.metadata.get('title')} / {doc.metadata.get('section', 'intro')}")
        print("   " + doc.page_content.replace("\n", " ")[:160] + "...\n")

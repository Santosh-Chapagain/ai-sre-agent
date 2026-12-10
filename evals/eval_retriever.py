# eval_retriever.py
# Retriever evaluation: does the runbook search bring the right context?
#   Retrieval: local and free (Ollama nomic-embed-text + pgvector), exactly like the knowledge tool.
#   Judge:     OpenAI gpt-4o-mini grades the retrieved context (costs a few cents).
#
# Run from the project folder (Docker postgres + Ollama running, OPENAI_API_KEY in .env):
#   uv run --project mcp-servers --with deepeval --with python-dotenv python -m evals.eval_retriever
from pathlib import Path

from dotenv import load_dotenv

from deepeval import evaluate
from deepeval.test_case import LLMTestCase
from deepeval.metrics import ContextualRecallMetric, ContextualPrecisionMetric

from langchain_postgres import PGVector
from sre_mcp import knowledge
from sre_mcp.config import EMBED_MODEL, KNOWLEDGE_DB_URL
from evals.harness import load_goldens, summarize_by_metric, print_summary

load_dotenv()

GOLDEN_PATH = Path(__file__).parent / "goldens" / "retriever_goldens.json"
JUDGE_MODEL = "gpt-4o-mini"
THRESHOLD = 0.7
TOP_K = 3
MIN_SCORE = 0.55    # the same cutoff as knowledge_server.py


def run(retriever):
    # 1. LOAD the golden set --- the fixed, human-authored truth
    goldens = load_goldens(GOLDEN_PATH)

    # 2. RUN THE INJECTED RETRIEVER on each question to fill retrieval_context,
    #    then build one test case per golden.
    test_cases = []
    for g in goldens:
        retrieved = retriever.invoke(g["query"])
        # each chunk keeps its runbook title + section, like the knowledge tool shows it to the agent
        retrieval_context = [
            f"{doc.metadata.get('title')} / {doc.metadata.get('section', 'intro')}\n{doc.page_content}"
            for doc in retrieved
        ]

        test_cases.append(
            LLMTestCase(
                input=g["query"],
                expected_output=g["ideal_answer"],
                retrieval_context=retrieval_context,
                actual_output="(generator not evaluated in this run)",
            )
        )

    # 3. THE METRICS --- recall (did we miss?) and precision (ranked well?)
    metrics = [
        ContextualRecallMetric(threshold=THRESHOLD, model=JUDGE_MODEL, include_reason=True),
        ContextualPrecisionMetric(threshold=THRESHOLD, model=JUDGE_MODEL, include_reason=True),
    ]

    # 4. EVALUATE --- every metric on every case, batched + parallel, printed report.
    #    hyperparameters travel with the run so the report is tagged with the config.
    result = evaluate(
        test_cases=test_cases,
        metrics=metrics,
        hyperparameters={
            "retriever": "pgvector-similarity",
            "embedding_model": EMBED_MODEL,               # nomic-embed-text, via Ollama
            "splitter": "markdown headers + recursive",
            "chunk_size": 800,
            "chunk_overlap": 100,
            "top_k": TOP_K,
            "min_score": MIN_SCORE,
            "judge_model": JUDGE_MODEL,
            "golden_set": GOLDEN_PATH.name,
        },
    )
    return summarize_by_metric(result)


def runbook_retriever():
    """The runbook search as a LangChain retriever: top 3 chunks, weak ones (below 0.55) dropped."""
    store = PGVector(knowledge.embeddings, collection_name="runbooks", connection=KNOWLEDGE_DB_URL)
    return store.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs={"k": TOP_K, "score_threshold": MIN_SCORE},
    )


def run_local():
    """Standalone convenience: build the retriever, then run."""
    return run(runbook_retriever())


if __name__ == "__main__":
    print_summary("retriever", run_local())

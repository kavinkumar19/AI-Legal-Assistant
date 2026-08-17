import os
import faiss
import numpy as np
import pickle
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi

# ── Model Config ──────────────────────────────────────────────────────────────
# Must match EMBED_MODEL_NAME in ingest.py exactly
EMBED_MODEL_NAME = "BAAI/bge-m3"
model = None

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

def get_embedding_model():
    global model
    if model is None:
        try:
            model = SentenceTransformer(EMBED_MODEL_NAME, local_files_only=True)
        except Exception:
            model = SentenceTransformer(EMBED_MODEL_NAME)
    return model

# ── Paths ─────────────────────────────────────────────────────────────────────
VECTOR_DB_DIR = os.path.join(os.path.dirname(__file__), "vector_db")
INDEX_PATH    = os.path.join(VECTOR_DB_DIR, "faiss_index.index")
DOCS_PATH     = os.path.join(VECTOR_DB_DIR, "docs.pkl")
BM25_PATH     = os.path.join(VECTOR_DB_DIR, "bm25.pkl")

# ── Loaders ───────────────────────────────────────────────────────────────────

def load_vector_store():
    """Load FAISS index and document store."""
    if not os.path.exists(INDEX_PATH) or not os.path.exists(DOCS_PATH):
        return None, None
    try:
        index = faiss.read_index(INDEX_PATH)
        with open(DOCS_PATH, "rb") as f:
            docs = pickle.load(f)
        return index, docs
    except Exception as e:
        print(f"Error loading FAISS vector store: {e}")
        return None, None

def load_bm25():
    """Load BM25 index."""
    if not os.path.exists(BM25_PATH):
        return None
    try:
        with open(BM25_PATH, "rb") as f:
            return pickle.load(f)
    except Exception as e:
        print(f"Error loading BM25 index: {e}")
        return None

# ── Individual Retrievers ─────────────────────────────────────────────────────

def faiss_search(query: str, docs: list, index, k: int = 10):
    """Dense retrieval using FAISS + BGE-M3 embeddings."""
    embed_model  = get_embedding_model()
    query_vector = embed_model.encode([query], normalize_embeddings=True)
    query_vector = np.array(query_vector).astype("float32")

    distances, indices = index.search(query_vector, k)

    results = []
    for rank, idx in enumerate(indices[0]):
        if idx != -1 and idx < len(docs):
            results.append({
                "doc":  docs[idx],
                "rank": rank,          # 0-based rank (0 = best)
                "idx":  int(idx)
            })
    return results

def bm25_search(query: str, docs: list, bm25: BM25Okapi, k: int = 10):
    """Sparse retrieval using BM25 keyword matching."""
    tokenized_query = query.lower().split()
    scores          = bm25.get_scores(tokenized_query)
    top_indices     = np.argsort(scores)[::-1][:k]

    results = []
    for rank, idx in enumerate(top_indices):
        results.append({
            "doc":  docs[idx],
            "rank": rank,
            "idx":  int(idx)
        })
    return results

# ── Score Fusion (Reciprocal Rank Fusion) ─────────────────────────────────────
# RRF Score = Σ 1 / (k + rank)  where k=60 is a smoothing constant
# Higher score = better result

def reciprocal_rank_fusion(faiss_results, bm25_results, k_rrf: int = 60):
    """
    Combine FAISS and BM25 ranked lists using Reciprocal Rank Fusion.

    Pipeline:
        User Query
              │
         ┌────┴─────┐
         │          │
       FAISS       BM25
         │          │
         └────┬─────┘
              │
        Score Fusion (RRF)
              │
         Top Documents
    """
    scores = {}  # doc_idx -> cumulative RRF score

    for result in faiss_results:
        idx = result["idx"]
        scores[idx] = scores.get(idx, 0) + 1.0 / (k_rrf + result["rank"] + 1)

    for result in bm25_results:
        idx = result["idx"]
        scores[idx] = scores.get(idx, 0) + 1.0 / (k_rrf + result["rank"] + 1)

    return scores

# ── Main Hybrid Search ────────────────────────────────────────────────────────

def hybrid_search(query: str, k: int = 3):
    """
    Hybrid retrieval: FAISS (dense) + BM25 (sparse) with RRF score fusion.

    Returns top-k most relevant documents.
    """
    index, docs = load_vector_store()
    bm25        = load_bm25()

    if index is None or docs is None:
        print("FAISS index not found. Run ingest.py first.")
        return []

    # ── Step 1: Dense retrieval (FAISS) ──────────────────────────────────────
    faiss_results = faiss_search(query, docs, index, k=min(10, len(docs)))

    # ── Step 2: Sparse retrieval (BM25) ──────────────────────────────────────
    bm25_results = []
    if bm25 is not None:
        bm25_results = bm25_search(query, docs, bm25, k=min(10, len(docs)))
    else:
        print("BM25 index not found — falling back to FAISS only. Run ingest.py.")

    # ── Step 3: Score Fusion (RRF) ────────────────────────────────────────────
    fused_scores = reciprocal_rank_fusion(faiss_results, bm25_results)

    # ── Step 4: Rank and return top-k ────────────────────────────────────────
    ranked_indices = sorted(fused_scores, key=fused_scores.get, reverse=True)[:k]
    return [docs[i] for i in ranked_indices]


# ── Backward-compatible alias ─────────────────────────────────────────────────
def search_documents(query: str, k: int = 3):
    """Alias for hybrid_search — keeps existing code compatible."""
    return hybrid_search(query, k=k)

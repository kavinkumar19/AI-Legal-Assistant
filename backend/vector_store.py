import os
import numpy as np
import pickle
import httpx
from rank_bm25 import BM25Okapi

# ── Embedding Config ──────────────────────────────────────────────────────────
# Uses HuggingFace Inference API (free) on cloud deployments.
# Falls back to local sentence-transformers if HF_API_TOKEN is not set.
HF_API_TOKEN     = os.getenv("HF_API_TOKEN", "")
EMBED_MODEL_NAME = os.getenv("EMBED_MODEL_NAME", "BAAI/bge-m3")
HF_EMBED_URL     = f"https://api-inference.huggingface.co/models/{EMBED_MODEL_NAME}"

_local_model = None

def _get_local_model():
    """Load local sentence-transformers model (fallback when no HF_API_TOKEN)."""
    global _local_model
    if _local_model is None:
        from sentence_transformers import SentenceTransformer
        try:
            _local_model = SentenceTransformer(EMBED_MODEL_NAME, local_files_only=True)
        except Exception:
            _local_model = SentenceTransformer(EMBED_MODEL_NAME)
    return _local_model

def get_embedding(texts: list) -> np.ndarray:
    """
    Get embeddings for a list of texts.
    Uses HuggingFace Inference API if HF_API_TOKEN is set,
    otherwise falls back to local sentence-transformers.
    """
    if HF_API_TOKEN:
        return _hf_api_embed(texts)
    else:
        model = _get_local_model()
        return model.encode(texts, normalize_embeddings=True)

def _hf_api_embed(texts: list) -> np.ndarray:
    """Get embeddings from HuggingFace Inference API."""
    headers = {"Authorization": f"Bearer {HF_API_TOKEN}"}
    payload = {"inputs": texts, "options": {"wait_for_model": True}}
    try:
        response = httpx.post(HF_EMBED_URL, headers=headers, json=payload, timeout=60.0)
        response.raise_for_status()
        vectors = np.array(response.json(), dtype="float32")
        # Normalize
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.where(norms == 0, 1, norms)
        return vectors
    except Exception as e:
        print(f"HF API embedding failed: {e}. Falling back to local model.")
        model = _get_local_model()
        return model.encode(texts, normalize_embeddings=True)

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
        import faiss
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
    """Dense retrieval using FAISS + embeddings."""
    query_vector = get_embedding([query])
    query_vector = np.array(query_vector).astype("float32")

    distances, indices = index.search(query_vector, k)

    results = []
    for rank, idx in enumerate(indices[0]):
        if idx != -1 and idx < len(docs):
            results.append({
                "doc":  docs[idx],
                "rank": rank,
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

def reciprocal_rank_fusion(faiss_results, bm25_results, k_rrf: int = 60):
    """
    Combine FAISS and BM25 ranked lists using Reciprocal Rank Fusion.
    RRF Score = Σ 1 / (k + rank)
    """
    scores = {}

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
    Returns top-k most relevant documents. Returns [] if index not found.
    """
    index, docs = load_vector_store()
    bm25        = load_bm25()

    if index is None or docs is None:
        print("FAISS index not found — running without vector context.")
        return []

    # Step 1: Dense retrieval (FAISS)
    try:
        faiss_results = faiss_search(query, docs, index, k=min(10, len(docs)))
    except Exception as e:
        print(f"FAISS search failed: {e}")
        faiss_results = []

    # Step 2: Sparse retrieval (BM25)
    bm25_results = []
    if bm25 is not None:
        bm25_results = bm25_search(query, docs, bm25, k=min(10, len(docs)))

    # Step 3: Score Fusion (RRF)
    fused_scores = reciprocal_rank_fusion(faiss_results, bm25_results)

    # Step 4: Rank and return top-k
    ranked_indices = sorted(fused_scores, key=fused_scores.get, reverse=True)[:k]
    return [docs[i] for i in ranked_indices]


# ── Backward-compatible alias ─────────────────────────────────────────────────
def search_documents(query: str, k: int = 3):
    """Alias for hybrid_search — keeps existing code compatible."""
    return hybrid_search(query, k=k)

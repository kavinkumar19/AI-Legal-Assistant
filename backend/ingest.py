import os
import sys
import json
import pickle
import faiss
import numpy as np
import fitz  # PyMuPDF
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi

# Reconfigure stdout for UTF-8 output on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
VECTOR_DB_DIR = os.path.join(os.path.dirname(__file__), "vector_db")
INDEX_PATH = os.path.join(VECTOR_DB_DIR, "faiss_index.index")
DOCS_PATH  = os.path.join(VECTOR_DB_DIR, "docs.pkl")
BM25_PATH  = os.path.join(VECTOR_DB_DIR, "bm25.pkl")

EMBED_MODEL_NAME = "BAAI/bge-m3"  # must match vector_store.py

# ── Extractors ────────────────────────────────────────────────────────────────

def extract_text_from_pdf(pdf_path):
    """Extract text using PyMuPDF (fitz) — handles complex layouts and special chars."""
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page in doc:
            content = page.get_text("text")  # plain text extraction
            if content:
                text += content + "\n"
        doc.close()
        if text.strip():
            return text
        raise ValueError("Empty PDF text after PyMuPDF extraction")
    except Exception as e:
        # If PyMuPDF fails (e.g. file is text with .pdf extension), try plain text reading
        try:
            with open(pdf_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception as e2:
            print(f"Failed to read {pdf_path} as text: {e2}")
            return ""

def load_json_dataset(json_path):
    """Load JSON dataset — handles both list format and structured act JSON objects (e.g. {"sections": [...]})."""
    chunks = []
    default_source = os.path.basename(json_path)
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        items = []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            if "sections" in data and isinstance(data["sections"], list):
                items = data["sections"]
            elif "data" in data and isinstance(data["data"], list):
                items = data["data"]
            elif "items" in data and isinstance(data["items"], list):
                items = data["items"]
            else:
                for val in data.values():
                    if isinstance(val, list):
                        items = val
                        break

        for item in items:
            if not isinstance(item, dict):
                continue

            text_raw = item.get("text", "").strip()
            act = item.get("act", "")
            sec_num = item.get("section_number", "")
            sec_title = item.get("section_title", "")
            keywords = item.get("keywords", [])

            source = item.get("source") or default_source

            if text_raw:
                header_parts = []
                if act:
                    header_parts.append(f"Act: {act}")
                if sec_num or sec_title:
                    sec_str = f"Section {sec_num}" if sec_num else "Section"
                    if sec_title:
                        sec_str += f" - {sec_title}"
                    header_parts.append(sec_str)

                kw_str = f"\nKeywords: {', '.join(keywords)}" if keywords and isinstance(keywords, list) else ""

                if header_parts:
                    full_text = "\n".join(header_parts) + "\n" + text_raw + kw_str
                else:
                    full_text = text_raw

                chunks.append({"text": full_text, "source": source})

        print(f"  Loaded {len(chunks)} entries from {default_source}")
    except Exception as e:
        print(f"Error loading JSON dataset {json_path}: {e}")
    return chunks

# ── Chunker ───────────────────────────────────────────────────────────────────

def chunk_text(text, source_name, chunk_size=1000, overlap=150):
    """Sliding-window character chunker."""
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append({"text": chunk, "source": source_name})
        start += chunk_size - overlap
    return chunks

# ── Main pipeline ─────────────────────────────────────────────────────────────

def build_vector_db():
    os.makedirs(VECTOR_DB_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    all_chunks = []

    # Collect all supported files
    all_files = os.listdir(DATA_DIR)
    pdf_txt_files = [f for f in all_files if f.lower().endswith((".pdf", ".txt"))]
    json_files    = [f for f in all_files if f.lower().endswith(".json")]

    if not pdf_txt_files and not json_files:
        print("No documents found in data/ directory.")
        return

    # ── Process PDFs & TXTs ──────────────────────────────────────────────────
    for file in sorted(pdf_txt_files):
        file_path = os.path.join(DATA_DIR, file)
        print(f"\nExtracting text from {file}...")
        text = extract_text_from_pdf(file_path)
        if text.strip():
            chunks = chunk_text(text, file)
            all_chunks.extend(chunks)
            print(f"  -> {len(chunks)} chunks extracted from {file}")
        else:
            print(f"  [WARNING] No text extracted from {file}. Skipping.")

    # ── Process JSON datasets ────────────────────────────────────────────────
    for file in sorted(json_files):
        file_path = os.path.join(DATA_DIR, file)
        print(f"\nLoading JSON dataset: {file}...")
        chunks = load_json_dataset(file_path)
        all_chunks.extend(chunks)

    if not all_chunks:
        print("No content to index.")
        return

    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    # ── Embed & build FAISS index ────────────────────────────────────────────
    print(f"\nTotal passages to index: {len(all_chunks)}")
    print("Loading embedding model (BAAI/bge-m3)...")
    try:
        model = SentenceTransformer(EMBED_MODEL_NAME, local_files_only=True)
    except Exception:
        model = SentenceTransformer(EMBED_MODEL_NAME)

    print("Generating embeddings (BGE-M3)...")
    texts = [c["text"] for c in all_chunks]
    embeddings = model.encode(
        texts,
        show_progress_bar=True,
        batch_size=32,              # vectorized encoding
        normalize_embeddings=True,  # required for cosine-similarity correctness
    )
    embeddings = np.array(embeddings).astype("float32")

    dimension = embeddings.shape[1]
    index = faiss.IndexFlatL2(dimension)
    index.add(embeddings)

    faiss.write_index(index, INDEX_PATH)
    with open(DOCS_PATH, "wb") as f:
        pickle.dump(all_chunks, f)

    # ── Build & Save BM25 index ──────────────────────────────────────────────
    print("Building BM25 index...")
    tokenized_corpus = [doc["text"].lower().split() for doc in all_chunks]
    bm25 = BM25Okapi(tokenized_corpus)
    with open(BM25_PATH, "wb") as f:
        pickle.dump(bm25, f)
    print(f"[SUCCESS] BM25 index saved to: {BM25_PATH}")

    print(f"\n[SUCCESS] FAISS index built with {len(all_chunks)} passages!")
    print(f"Saved to: {VECTOR_DB_DIR}")

    # Summary by source
    sources = {}
    for c in all_chunks:
        sources[c["source"]] = sources.get(c["source"], 0) + 1
    print("\nChunks per document:")
    for src, count in sorted(sources.items()):
        print(f"   {src:<45} {count} chunks")

if __name__ == "__main__":
    build_vector_db()


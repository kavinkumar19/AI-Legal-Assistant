"""
prepare_training_data_v2.py
----------------------------
Converts ALL files in backend/data/ into an instruction-tuning JSONL dataset.
Handles JSON (multiple schemas), TXT, and PDF files.
Run from anywhere — uses absolute paths relative to this script's location.

Output: backend/training_data.jsonl
"""

import os
import json
import sys

# ── Path setup — works no matter where you run this script from ──────────────
SCRIPT_DIR    = os.path.dirname(os.path.abspath(__file__))
DATA_DIR      = os.path.join(SCRIPT_DIR, "data")
OUTPUT_PATH   = os.path.join(SCRIPT_DIR, "training_data.jsonl")

CHUNK_SIZE    = 1000
CHUNK_OVERLAP = 150

# ── Reconfigure stdout for UTF-8 on Windows ──────────────────────────────────
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# ── PDF Extractor ─────────────────────────────────────────────────────────────
def extract_text_from_pdf(pdf_path: str) -> str:
    try:
        import fitz  # PyMuPDF
        doc  = fitz.open(pdf_path)
        text = ""
        for page in doc:
            content = page.get_text("text")
            if content:
                text += content + "\n"
        doc.close()
        if text.strip():
            return text
        raise ValueError("Empty PDF")
    except Exception:
        try:
            with open(pdf_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception as e2:
            print(f"  Warning: Failed to read {pdf_path}: {e2}")
            return ""

# ── TXT Extractor ─────────────────────────────────────────────────────────────
def extract_text_from_txt(txt_path: str) -> str:
    with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

# ── JSON Loader — handles all schemas present in backend/data/ ────────────────
def load_json_dataset(json_path: str):
    """
    Handles:
      1. Plain list of {"text": ..., "source": ...}   -- legal_dataset.json
      2. List of section objects {"section_number", "section_title", "text", "act", ...}
      3. Top-level dict with "sections", "data", or "items" key
    """
    entries = []
    default_source = os.path.basename(json_path)
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Normalise to a flat list
        items = []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            for key in ("sections", "data", "items"):
                if key in data and isinstance(data[key], list):
                    items = data[key]
                    break
            if not items:
                for val in data.values():
                    if isinstance(val, list):
                        items = val
                        break

        for item in items:
            if not isinstance(item, dict):
                continue
            text_raw = item.get("text", "").strip()
            if not text_raw:
                continue

            act       = item.get("act", "")
            sec_num   = item.get("section_number", "")
            sec_title = item.get("section_title", "")
            source    = item.get("source") or default_source

            # Build a header so the model knows the legal context
            header_parts = []
            if act:
                header_parts.append(f"Act: {act}")
            if sec_num or sec_title:
                sec_str = f"Section {sec_num}" if sec_num else "Section"
                if sec_title:
                    sec_str += f" - {sec_title}"
                header_parts.append(sec_str)

            full_text = ("\n".join(header_parts) + "\n" + text_raw) if header_parts else text_raw
            entries.append({"text": full_text, "source": source})

    except Exception as e:
        print(f"  Warning: Error loading {json_path}: {e}")
    return entries

# ── Chunker (sliding window) ──────────────────────────────────────────────────
def chunk_text(text: str, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    chunks, start = [], 0
    while start < len(text):
        chunk = text[start:start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks

# ── Instruction pairs builder ─────────────────────────────────────────────────
def make_pairs(text: str, source: str):
    """Creates instruction/output pairs for fine-tuning."""
    source_clean = source.replace(".json", "").replace(".txt", "").replace(".pdf", "")
    return [
        {
            "instruction": f"You are NIRAL Legal AI. Explain the following legal provision from '{source_clean}' in simple terms.",
            "input": "",
            "output": text,
        },
        {
            "instruction": f"As an Indian legal assistant, summarize what '{source_clean}' says about this topic.",
            "input": "",
            "output": text,
        },
        {
            "instruction": "What does Indian law say about this?",
            "input": text[:300],
            "output": text,
        },
    ]

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    if not os.path.isdir(DATA_DIR):
        print(f"ERROR: Data directory not found: {DATA_DIR}")
        sys.exit(1)

    print(f"Reading from : {DATA_DIR}")
    print(f"Output to    : {OUTPUT_PATH}\n")

    all_examples = []
    total_chunks = 0

    for filename in sorted(os.listdir(DATA_DIR)):
        path  = os.path.join(DATA_DIR, filename)
        lower = filename.lower()

        if lower.endswith(".json"):
            print(f"  [JSON] {filename}")
            entries = load_json_dataset(path)
            for entry in entries:
                all_examples.extend(make_pairs(entry["text"], entry["source"]))
                total_chunks += 1
            print(f"         -> {len(entries)} entries = {len(entries)*3} examples")

        elif lower.endswith(".txt"):
            print(f"  [TXT]  {filename}")
            text   = extract_text_from_txt(path)
            chunks = chunk_text(text)
            for chunk in chunks:
                all_examples.extend(make_pairs(chunk, filename))
            total_chunks += len(chunks)
            print(f"         -> {len(chunks)} chunks = {len(chunks)*3} examples")

        elif lower.endswith(".pdf"):
            print(f"  [PDF]  {filename}")
            text   = extract_text_from_pdf(path)
            chunks = chunk_text(text)
            for chunk in chunks:
                all_examples.extend(make_pairs(chunk, filename))
            total_chunks += len(chunks)
            print(f"         -> {len(chunks)} chunks = {len(chunks)*3} examples")

        else:
            print(f"  [SKIP] {filename}")

    # Write JSONL
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        for ex in all_examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")

    print(f"\nDone!")
    print(f"   Total source chunks  : {total_chunks}")
    print(f"   Total JSONL examples : {len(all_examples)}")
    print(f"   Output               : {OUTPUT_PATH}")

if __name__ == "__main__":
    main()

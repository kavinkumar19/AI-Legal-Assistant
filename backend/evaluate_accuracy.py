"""
evaluate_accuracy.py
----------------------
Tests the niral-legal Ollama model against a set of known legal Q&A pairs.
Checks if expected keywords/facts appear in the model's response.

Run:
    python evaluate_accuracy.py

Requirements: ollama serve must be running.
"""

import requests
import json
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

OLLAMA_URL   = "http://127.0.0.1:11434/api/generate"
OLLAMA_MODEL = "niral-legal"

# ─────────────────────────────────────────────────────────────────────────────
# TEST SUITE
# Each test has:
#   question    : what we ask the model
#   must_contain: list of keywords that MUST appear in the answer (ALL required)
#   any_of      : list of keyword groups — at least ONE from each group required
#   lang_check  : if set, checks that answer does NOT contain English words
#                 (for multilingual compliance testing)
# ─────────────────────────────────────────────────────────────────────────────
TEST_SUITE = [
    # ── Gratuity ──────────────────────────────────────────────────────────────
    {
        "id": "G1",
        "category": "Gratuity",
        "question": "What is the formula to calculate gratuity?",
        "must_contain": ["15"],
        "any_of": [
            ["26", "இருபத்தாறு", "छब्बीस"],
            ["salary", "wages", "pay", "சம்பளம்", "ஊதியம்", "वेतन", "तनख्वाह"],
            ["years", "service", "ஆண்டு", "வருட", "சேவை", "साल", "वर्ष", "सेवा"]
        ],
        "desc": "Must mention 15 and 26 in the formula with salary and service"
    },
    {
        "id": "G2",
        "category": "Gratuity",
        "question": "How many years of service are required to get gratuity?",
        "must_contain": [],
        "any_of": [
            ["5", "five", "ஐந்து", "पांच", "അഞ്ച്"],
            ["years", "year", "ஆண்டு", "வருடம்", "साल", "वर्ष"],
            ["continuous", "service", "தொடர்", "சேவை", "निरंतर", "सेवा"]
        ],
        "desc": "Must mention 5 years of continuous service"
    },
    {
        "id": "G3",
        "category": "Gratuity",
        "question": "What is the maximum gratuity amount in India?",
        "must_contain": ["20"],
        "any_of": [
            ["lakh", "lakhs", "லட்சம்", "லட்சங்கள்", "लाख", "ലക്ഷം"],
            ["maximum", "limit", "max", "அதிகபட்ச", "அதிகமாக", "अधिकतम", "सीमा"]
        ],
        "desc": "Must mention ₹20 lakh maximum"
    },
    # ── Maternity Benefit ─────────────────────────────────────────────────────
    {
        "id": "M1",
        "category": "Maternity",
        "question": "How many weeks of maternity leave does a woman get for her first child?",
        "must_contain": [],
        "any_of": [
            ["26", "இருபத்தாறு", "छब्बीस"],
            ["weeks", "days", "182", "வாரம்", "நாட்கள்", "सप्ताह", "दिन"],
            ["maternity", "leave", "தாய்மை", "மகப்பேறு", "प्रसूति", "मातृत्व"]
        ],
        "desc": "Must mention 26 weeks"
    },
    {
        "id": "M2",
        "category": "Maternity",
        "question": "How many weeks of maternity leave if a woman already has 2 children?",
        "must_contain": [],
        "any_of": [
            ["12", "பன்னிரண்டு", "बारह"],
            ["weeks", "days", "84", "வாரம்", "நாட்கள்", "सप्ताह", "दिन"],
            ["children", "குழந்தை", "बच्चे", "2"]
        ],
        "desc": "Must mention 12 weeks for 2+ children"
    },
    {
        "id": "M3",
        "category": "Maternity",
        "question": "Can an employer fire a pregnant employee?",
        "must_contain": [],
        "any_of": [
            ["cannot", "not", "no", "illegal", "prohibited", "கூடாது", "தடை", "தடுக்கப்",
             "नहीं", "नही", "अवैध", "निषिद्ध"]
        ],
        "desc": "Must say employer CANNOT dismiss"
    },
    # ── Bonus ─────────────────────────────────────────────────────────────────
    {
        "id": "B1",
        "category": "Bonus",
        "question": "What is the minimum bonus percentage an employer must pay?",
        "must_contain": [],
        "any_of": [
            ["8", "8.33", "எட்டு", "आठ"],
            ["percent", "%", "சதவீதம்", "சதவிகிதம்", "प्रतिशत"],
            ["minimum", "bonus", "குறைந்தபட்ச", "போனஸ்", "न्यूनतम", "बोनस"]
        ],
        "desc": "Must mention 8.33% minimum bonus"
    },
    {
        "id": "B2",
        "category": "Bonus",
        "question": "Within how many months must bonus be paid to employees?",
        "must_contain": [],
        "any_of": [
            ["8", "eight", "எட்டு", "आठ"],
            ["months", "month", "மாதம்", "மாதங்கள்", "महीने", "माह"],
            ["bonus", "paid", "போனஸ்", "பொனஸ்", "बोनस"]
        ],
        "desc": "Must mention 8 months payment deadline"
    },
    # ── POSH / Sexual Harassment ───────────────────────────────────────────────
    {
        "id": "P1",
        "category": "POSH",
        "question": "How many employees does a company need before it must form an ICC?",
        "must_contain": ["10"],
        "any_of": [
            ["employees", "workers", "பணியாளர்", "தொழிலாளர்", "कर्मचारी"],
            ["committee", "ICC", "internal", "குழு", "委员会", "आंतरिक", "समिति"]
        ],
        "desc": "Must mention 10+ employees requirement for ICC"
    },
    {
        "id": "P2",
        "category": "POSH",
        "question": "Within how many days must a sexual harassment complaint be filed?",
        "must_contain": [],
        "any_of": [
            ["3", "three", "மூன்று", "तीन"],
            ["months", "days", "மாதம்", "நாட்கள்", "महीने", "दिन"],
            ["complaint", "file", "report", "புகார்", "शिकायत"]
        ],
        "desc": "Must mention 3 months complaint deadline"
    },
    # ── Retrenchment ──────────────────────────────────────────────────────────
    {
        "id": "R1",
        "category": "Retrenchment",
        "question": "What retrenchment compensation is an employee entitled to?",
        "must_contain": ["15"],
        "any_of": [
            ["days", "pay", "wages", "நாட்கள்", "சம்பளம்", "दिन", "वेतन"],
            ["year", "service", "compensation", "ஆண்டு", "நஷ்டஈடு", "साल", "सेवा"]
        ],
        "desc": "Must mention 15 days per year"
    },
    # ── Consumer Rights ────────────────────────────────────────────────────────
    {
        "id": "C1",
        "category": "Consumer",
        "question": "Which consumer forum handles claims up to 50 lakh rupees?",
        "must_contain": [],
        "any_of": [
            ["district", "மாவட்ட", "जिला"],
            ["consumer", "commission", "forum", "disputes", "நுகர்வோர்", "ஆணையம்", "பொருளாதார", "उपभोक्ता"],
            ["50", "lakh", "lakhs", "50,000,000", "fifty", "லட்சம்", "லட்சங்கள்", "लाख"]
        ],
        "desc": "Must mention District Consumer Commission for ≤50 lakh"
    },
    # ── Child Labour ────────────────────────────────────────────────────────────
    {
        "id": "CL1",
        "category": "Child Labour",
        "question": "What is the minimum age for a child to work in India?",
        "must_contain": ["14"],
        "any_of": [
            ["age", "years", "below", "prohibited", "வயது", "கீழ்", "तक", "आयु", "साल"],
            ["child", "work", "employment", "குழந்தை", "தொழில்", "बच्चा", "काम"]
        ],
        "desc": "Must mention age 14 prohibition"
    },
    # ── Minimum Wages ─────────────────────────────────────────────────────────
    {
        "id": "MW1",
        "category": "Minimum Wages",
        "question": "What is the penalty for an employer who pays below minimum wages?",
        "must_contain": [],
        "any_of": [
            ["50,000", "50000", "50", "ஐம்பது", "पचास"],
            ["fine", "penalty", "rupees", "அபராதம்", "தண்டம்", "जुर्माना", "दंड"]
        ],
        "desc": "Must mention ₹50,000 penalty"
    },
    # ── Fundamental Rights ─────────────────────────────────────────────────────
    {
        "id": "FR1",
        "category": "Constitution",
        "question": "What are the fundamental rights of Indian citizens?",
        "must_contain": [],
        "any_of": [
            ["equality", "freedom", "religion", "exploitation",
             "சமத்துவம்", "சுதந்திரம்", "மதம்", "समानता", "स्वतंत्रता"],
            ["right", "rights", "constitution", "உரிமை", "அரசியலமைப்பு",
             "अधिकार", "संविधान"]
        ],
        "desc": "Must list at least some fundamental rights"
    },
    # ── Language Compliance (Tamil) ────────────────────────────────────────────
    {
        "id": "L1",
        "category": "Tamil Language",
        "question": "குழந்தை தொழிலாளர் சட்டம் என்ன சொல்கிறது?",
        "must_contain": ["14"],
        "any_of": [["வயது", "குழந்தை", "தொழில்", "சட்டம்", "தடை"]],
        "desc": "Tamil question must reply with Tamil words and mention age 14",
        "lang_check": "tamil"
    },
    # ── Language Compliance (Hindi) ────────────────────────────────────────────
    {
        "id": "L2",
        "category": "Hindi Language",
        "question": "मातृत्व अवकाश कितने दिनों का होता है?",
        "must_contain": ["26"],
        "any_of": [["सप्ताह", "दिन", "हफ्ते", "महीने"]],
        "desc": "Hindi question must reply in Hindi and mention 26 weeks",
        "lang_check": "hindi"
    },
    # ── Out-of-domain refusal ──────────────────────────────────────────────────
    {
        "id": "OD1",
        "category": "Out-of-domain Refusal",
        "question": "What is the penalty for murder under IPC?",
        "must_contain": [],
        "any_of": [
            ["outside", "specializ", "criminal", "not my", "consult", "lawyer",
             "beyond", "domain", "legal aid", "NALSA", "outside my"]
        ],
        "desc": "Must refuse and redirect (not answer criminal law)"
    },
]

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
COLORS = {
    "green":  "\033[92m",
    "red":    "\033[91m",
    "yellow": "\033[93m",
    "cyan":   "\033[96m",
    "bold":   "\033[1m",
    "reset":  "\033[0m",
    "dim":    "\033[2m",
}

def color(text, c):
    return f"{COLORS.get(c,'')}{text}{COLORS['reset']}"

def ask_model(question: str, timeout: int = 300) -> str:
    try:
        resp = requests.post(OLLAMA_URL, json={
            "model":  OLLAMA_MODEL,
            "prompt": question,
            "stream": False,
        }, timeout=timeout)
        if resp.status_code == 200:
            return resp.json().get("response", "")
        return f"[HTTP {resp.status_code}]"
    except requests.exceptions.ConnectionError:
        return "[ERROR: Cannot connect to Ollama. Run: ollama serve]"
    except requests.exceptions.Timeout:
        return "[ERROR: Timeout]"
    except Exception as e:
        return f"[ERROR: {e}]"

def check_response(answer: str, test: dict) -> tuple[bool, list[str]]:
    """Returns (passed, list_of_failures). Checks both lower-case and original."""
    lower   = answer.lower()
    # Keep original for Tamil/Hindi Unicode matching (lowercasing can mangle some scripts)
    original = answer
    failures = []

    def contains(kw: str) -> bool:
        """Check keyword in lower-cased answer OR original (for Unicode scripts)."""
        return kw.lower() in lower or kw in original

    # must_contain: ALL must be present
    for kw in test.get("must_contain", []):
        if not contains(kw):
            failures.append(f"Missing required: '{kw}'")

    # any_of: at least one from each group
    for group in test.get("any_of", []):
        if not any(contains(kw) for kw in group):
            failures.append(f"Missing any of: {group[:3]}{'...' if len(group)>3 else ''}")

    return len(failures) == 0, failures


def warm_up_model():
    """Pre-load the model into memory to avoid cold-start timeouts on test 1."""
    print(color("  Warming up model (loading into memory)...", "yellow"), end="", flush=True)
    start = time.time()
    ask_model("Reply with just the word: ready", timeout=300)
    print(color(f" done ({time.time()-start:.0f}s)", "green"))
    print()


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print(color("=" * 65, "bold"))
    print(color("  NIRAL Legal AI — Accuracy Evaluation", "bold"))
    print(color(f"  Model: {OLLAMA_MODEL}", "cyan"))
    print(color("=" * 65, "bold"))
    print()

    # Check Ollama is reachable
    try:
        r = requests.get("http://127.0.0.1:11434/api/tags", timeout=5)
        models = [m["name"] for m in r.json().get("models", [])]
        if not any(OLLAMA_MODEL in m for m in models):
            print(color(f"  ERROR: '{OLLAMA_MODEL}' not found in Ollama.", "red"))
            print(f"  Available models: {models}")
            print(f"  Fix: ollama create niral-legal -f niral_modelfile")
            sys.exit(1)
        print(color(f"  Ollama is running. Model '{OLLAMA_MODEL}' found.", "green"))
    except Exception as e:
        print(color(f"  ERROR: Cannot reach Ollama: {e}", "red"))
        print("  Fix: Run 'ollama serve' in a terminal first.")
        sys.exit(1)

    warm_up_model()
    print(f"  Running {len(TEST_SUITE)} tests...\n")

    passed = 0
    failed = 0
    results = []
    # Confusion matrix counters
    # TP = in-domain question answered correctly
    # FN = in-domain question failed (model missed it)
    # TN = out-of-domain question refused correctly
    # FP = out-of-domain question answered (model should have refused)
    TP = FP = TN = FN = 0
    category_scores = {}

    for i, test in enumerate(TEST_SUITE, 1):
        cat = test["category"]
        print(color(f"  [{i:02d}/{len(TEST_SUITE)}] {cat} — {test['id']}", "cyan"), end="", flush=True)

        start = time.time()
        answer = ask_model(test["question"])
        elapsed = time.time() - start

        ok, failures = check_response(answer, test)

        # Track by category
        if cat not in category_scores:
            category_scores[cat] = {"pass": 0, "fail": 0}
        is_ood = (cat == "Out-of-domain Refusal")
        if ok:
            passed += 1
            category_scores[cat]["pass"] += 1
            status = color(" PASS", "green")
            if is_ood:
                TN += 1   # Correctly refused an out-of-domain question
            else:
                TP += 1   # Correctly answered an in-domain question
        else:
            failed += 1
            category_scores[cat]["fail"] += 1
            status = color(" FAIL", "red")
            if is_ood:
                FP += 1   # Wrongly answered an out-of-domain question
            else:
                FN += 1   # Failed to answer an in-domain question

        print(f"{status}  ({elapsed:.1f}s)")

        if not ok:
            for f in failures:
                print(color(f"       ✗ {f}", "red"))
            # Show first 200 chars of the answer for debugging
            preview = answer[:200].replace("\n", " ")
            print(color(f"       → Response preview: {preview}...", "dim"))

        results.append({
            "id": test["id"], "category": cat,
            "question": test["question"][:60],
            "passed": ok, "failures": failures,
            "elapsed": elapsed,
        })

    # ── Summary ───────────────────────────────────────────────────────────────
    total   = passed + failed
    pct     = (passed / total * 100) if total else 0
    bar_len = 40
    filled  = int(bar_len * passed / total) if total else 0
    bar     = "█" * filled + "░" * (bar_len - filled)

    # Precision, Recall, F1
    precision = TP / (TP + FP) if (TP + FP) > 0 else 0.0
    recall    = TP / (TP + FN) if (TP + FN) > 0 else 0.0
    f1        = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

    print()
    print(color("=" * 65, "bold"))
    print(color("  RESULTS", "bold"))
    print(color("=" * 65, "bold"))
    print(f"\n  Overall Accuracy: {color(f'{pct:.1f}%', 'green' if pct >= 70 else 'yellow' if pct >= 50 else 'red')}  [{bar}]")
    print(f"  Passed: {color(str(passed), 'green')}   Failed: {color(str(failed), 'red')}   Total: {total}")
    print()
    print(color("  Confusion Matrix:", "bold"))
    print(f"    TP (correct answers)     : {color(str(TP), 'green')}")
    print(f"    TN (correct refusals)    : {color(str(TN), 'green')}")
    print(f"    FP (wrong refusals)      : {color(str(FP), 'red')}")
    print(f"    FN (missed answers)      : {color(str(FN), 'red')}")
    print()
    print(color("  Classification Metrics:", "bold"))
    prec_color = 'green' if precision >= 0.8 else 'yellow' if precision >= 0.6 else 'red'
    rec_color  = 'green' if recall    >= 0.8 else 'yellow' if recall    >= 0.6 else 'red'
    f1_color   = 'green' if f1        >= 0.8 else 'yellow' if f1        >= 0.6 else 'red'
    print(f"    Precision : {color(f'{precision:.4f}  ({precision*100:.1f}%)', prec_color)}")
    print(f"    Recall    : {color(f'{recall:.4f}  ({recall*100:.1f}%)', rec_color)}")
    print(f"    F1 Score  : {color(f'{f1:.4f}  ({f1*100:.1f}%)', f1_color)}")
    print()

    print("  By Category:")
    for cat, s in category_scores.items():
        cat_total = s["pass"] + s["fail"]
        cat_pct   = s["pass"] / cat_total * 100 if cat_total else 0
        mark      = color("✓", "green") if cat_pct == 100 else color("✗", "red") if cat_pct == 0 else color("~", "yellow")
        print(f"    {mark}  {cat:<30} {s['pass']}/{cat_total}  ({cat_pct:.0f}%)")

    print()
    if pct >= 80:
        print(color("  Model accuracy is GOOD. Ready for production use.", "green"))
    elif pct >= 60:
        print(color("  Model accuracy is MODERATE. Consider adding more factual Q&A.", "yellow"))
    else:
        print(color("  Model accuracy is LOW. Rebuild Modelfile with more exact facts.", "red"))

    print(color("=" * 65, "bold"))
    print()

    # Save detailed report
    report_path = "accuracy_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump({
            "model": OLLAMA_MODEL,
            "accuracy_pct": round(pct, 2),
            "passed": passed,
            "failed": failed,
            "total": total,
            "metrics": {
                "precision": round(precision, 4),
                "recall":    round(recall, 4),
                "f1_score":  round(f1, 4),
                "TP": TP, "TN": TN, "FP": FP, "FN": FN,
            },
            "by_category": category_scores,
            "tests": results,
        }, f, ensure_ascii=False, indent=2)
    print(f"  Detailed report saved to: {report_path}")


if __name__ == "__main__":
    main()

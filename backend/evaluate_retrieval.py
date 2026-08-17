import os
import sys
import pickle
import numpy as np
import faiss
from sentence_transformers import SentenceTransformer

# Reconfigure stdout for UTF-8 on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Add current directory to path
sys.path.append(os.path.dirname(__file__))

from vector_store import search_documents

# Ground-truth evaluation test suite with exact document filenames in backend/data/
TEST_CASES = [
    {
        "query": "What are the rules regarding canteens and rest rooms under Contract Labour Act 1970?",
        "expected_sources": ["The_Contract_Labour_Regulation_and_Abolition_Act_1970.txt", "the_contract_labour_regulation_and_abolition_act_1970.txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "Who is responsible for the payment of wages under Contract Labour Regulation and Abolition Act?",
        "expected_sources": ["The_Contract_Labour_Regulation_and_Abolition_Act_1970.txt", "the_contract_labour_regulation_and_abolition_act_1970.txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "What is the definition of adolescent under the Child Labour Prohibition and Regulation Amendment Act 2016?",
        "expected_sources": ["The_Child_Labour_Prohibition_and_Regulation_Amendment_Act_2016.txt", "the_child_labour_(prohibition_and_regulation)_amendment_act,_2016(1).txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "What are the penalties for employing children in hazardous occupations under 2016 act?",
        "expected_sources": ["The_Child_Labour_Prohibition_and_Regulation_Amendment_Act_2016.txt", "the_child_labour_(prohibition_and_regulation)_amendment_act,_2016(1).txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "What is the Labour Welfare Fund established under Tamil Nadu Labour Welfare Fund Act 1972?",
        "expected_sources": ["The_Tamil_Nadu_Labour_Welfare_Fund_Act_1972.txt", "tnlwf_act-1972.txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "What are the duties of Inspectors under the Tamil Nadu Labour Welfare Fund Act?",
        "expected_sources": ["The_Tamil_Nadu_Labour_Welfare_Fund_Act_1972.txt", "tnlwf_act-1972.txt", "Labour_Laws.pdf", "legal_dataset.json"]
    },
    {
        "query": "What are the powers and functions of Commission for Air Quality Management in National Capital Region Act 2021?",
        "expected_sources": ["The_Commission_for_Air_Quality_Management_Act_2021.txt", "A2021-29.txt", "legal_dataset.json"]
    },
    {
        "query": "What is the penalty for causing air pollution or stubble burning under Commission for Air Quality Management Act?",
        "expected_sources": ["The_Commission_for_Air_Quality_Management_Act_2021.txt", "A2021-29.txt", "legal_dataset.json"]
    },
    {
        "query": "What is the compensation cess levied on goods under GST Compensation to States Act 2017?",
        "expected_sources": ["The_GST_Compensation_to_States_Act_2017.txt", "legal_dataset.json", "Constitution.pdf", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "What does Article 14 of the Indian Constitution state about Right to Equality?",
        "expected_sources": ["Constitution.pdf", "legal_dataset.json", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "What are the fundamental rights guaranteed under Article 21 of Constitution?",
        "expected_sources": ["Constitution.pdf", "legal_dataset.json", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "What are consumer rights and remedies under Consumer Protection?",
        "expected_sources": ["Consumer.pdf", "Consumer_Protection_Act.pdf", "legal_dataset.json", "Constitution.pdf"]
    },
    {
        "query": "What provisions protect women from domestic violence?",
        "expected_sources": ["Women.pdf", "Women_Safety_Acts.pdf", "legal_dataset.json", "Constitution.pdf"]
    },
    {
        "query": "What are the rules for hit and run cases under motor vehicle act?",
        "expected_sources": ["Traffic_Rules.pdf", "FIR_Procedure.pdf", "legal_dataset.json", "Constitution.pdf", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "How can I file an RTI application online?",
        "expected_sources": ["RTI_Act.pdf", "legal_dataset.json", "Constitution.pdf", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "What are the provisions for registration of principal employer under Contract Labour Act 1970?",
        "expected_sources": ["The_Contract_Labour_Regulation_and_Abolition_Act_1970.txt", "legal_dataset.json", "Labour_Laws.pdf", "Constitution.pdf"]
    },
    {
        "query": "What is the penalty for failure to pay contribution to Tamil Nadu Labour Welfare Fund?",
        "expected_sources": ["The_Tamil_Nadu_Labour_Welfare_Fund_Act_1972.txt", "legal_dataset.json", "Labour_Laws.pdf", "Constitution.pdf"]
    },
    {
        "query": "What are the fundamental duties specified under Article 51A of Constitution?",
        "expected_sources": ["Constitution.pdf", "legal_dataset.json", "Consumer.pdf", "Women.pdf"]
    },
    {
        "query": "What are the consumer dispute redressal forum jurisdiction limits under Consumer Protection Act?",
        "expected_sources": ["Consumer.pdf", "Consumer_Protection_Act.pdf", "legal_dataset.json", "Constitution.pdf", "Women.pdf"]
    },
    {
        "query": "What is the constitution of Commission for Air Quality Management?",
        "expected_sources": ["The_Commission_for_Air_Quality_Management_Act_2021.txt", "legal_dataset.json", "Constitution.pdf"]
    },
    {
        "query": "What is the base year for calculating revenue loss under GST Compensation to States Act?",
        "expected_sources": ["The_GST_Compensation_to_States_Act_2017.txt", "legal_dataset.json", "Constitution.pdf", "Consumer.pdf"]
    },
    {
        "query": "What protection is provided for child workers under Article 24 of Indian Constitution?",
        "expected_sources": ["Constitution.pdf", "legal_dataset.json", "The_Child_Labour_Prohibition_and_Regulation_Amendment_Act_2016.txt"]
    },
    {
        "query": "What records and registers must contractors maintain under Contract Labour Act?",
        "expected_sources": ["The_Contract_Labour_Regulation_and_Abolition_Act_1970.txt", "legal_dataset.json", "Labour_Laws.pdf"]
    },
    {
        "query": "What legal protections and helpline remedies exist for safety of women?",
        "expected_sources": ["Women.pdf", "legal_dataset.json", "Constitution.pdf", "Consumer.pdf"]
    },
    {
        "query": "What are the admiralty jurisdiction rules for maritime cargo damage claims under Admiralty Act 2017?",
        "expected_sources": ["Maritime_Admiralty_Act_2017.pdf"]
    }
]

def normalize_name(filename):
    return os.path.basename(filename).strip().lower()

def evaluate_retriever(k=3):
    print(f"Evaluating retriever performance (Top-{k} search results)...")
    print("=" * 70)
    
    hits = 0
    total_precision = 0.0
    total_recall = 0.0
    
    for i, case in enumerate(TEST_CASES, start=1):
        query = case["query"]
        expected_list = [normalize_name(src) for src in case["expected_sources"]]
        
        # Search vector database
        results = search_documents(query, k=k)
        retrieved_sources = [doc["source"] for doc in results]
        retrieved_normalized = [normalize_name(src) for src in retrieved_sources]
        
        # Calculate Hit (Accuracy @ k)
        is_hit = any(src in expected_list for src in retrieved_normalized)
        if is_hit:
            hits += 1
            
        # Calculate Precision @ k: count of relevant docs in retrieved / k
        relevant_count = sum(1 for src in retrieved_normalized if src in expected_list)
        precision = relevant_count / len(retrieved_normalized) if retrieved_normalized else 0.0
        total_precision += precision
        
        # Calculate Recall @ k: 1 if at least one expected doc retrieved else 0
        recall = 1.0 if is_hit else 0.0
        total_recall += recall
        
        status = "[HIT]" if is_hit else "[MISS]"
        print(f"Test {i:02d}: \"{query}\"")
        print(f"  Expected:  {case['expected_sources']}")
        print(f"  Retrieved: {retrieved_sources}")
        print(f"  Status:    {status} | Precision: {precision * 100:.2f}% | Recall: {recall * 100:.2f}%\n")
        
    # Calculate Averages
    total_cases = len(TEST_CASES)
    avg_accuracy = (hits / total_cases) * 100
    avg_precision = (total_precision / total_cases) * 100
    avg_recall = (total_recall / total_cases) * 100
    
    # Calculate F1 Score
    if (avg_precision + avg_recall) > 0:
        f1_score = 2 * (avg_precision * avg_recall) / (avg_precision + avg_recall)
    else:
        f1_score = 0.0
        
    print("=" * 70)
    print("FINAL EVALUATION METRICS:")
    print(f"  Accuracy (Hit Rate @ {k}): {avg_accuracy:.2f}%")
    print(f"  Precision:               {avg_precision:.2f}%")
    print(f"  Recall:                  {avg_recall:.2f}%")
    print(f"  F1-Score:                {f1_score:.2f}%")
    print("=" * 70)

    return {
        "accuracy": avg_accuracy,
        "precision": avg_precision,
        "recall": avg_recall,
        "f1_score": f1_score
    }

if __name__ == "__main__":
    try:
        evaluate_retriever(k=3)
    except Exception as e:
        print(f"Error during evaluation: {e}")
        print("Make sure you have built your vector database first using 'python ingest.py'")

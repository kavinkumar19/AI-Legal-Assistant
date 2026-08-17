from fastapi import APIRouter, HTTPException, Depends
from typing import Optional
from models import ChatQuery
from vector_store import search_documents
from ollama_client import generate_answer
from auth import get_current_user, get_optional_current_user
from database import chat_history_collection
from datetime import datetime

router = APIRouter()

# ── Chat ─────────────────────────────────────────────────────────────────────

# ── Language code → name map ──────────────────────────────────────────────────
LANG_NAMES = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "ml-IN": "Malayalam",
}

@router.post("/chat")
async def chat_endpoint(query: ChatQuery, current_user: Optional[dict] = Depends(get_optional_current_user)):
    question = query.question
    lang_name = LANG_NAMES.get(query.language or "en-IN", "English")

    # 1. Search relevant documents
    relevant_docs = search_documents(question, k=3)

    context = ""
    if relevant_docs:
        context = "\n\n".join(doc["text"] for doc in relevant_docs)

    # 2. Formulate Prompt — language instruction in both English and the target language
    LANG_NATIVE_INSTRUCTION = {
        "Tamil":     "நீங்கள் தமிழில் மட்டும் பதில் அளிக்க வேண்டும். ஆங்கிலം பயன்படுத்தாதீர்கள்.",
        "Hindi":     "आपको केवल हिंदी में उत्तर देना है। अंग्रेज़ी का उपयोग न करें।",
        "Malayalam": "നിങ്ങൾ മലയാളത്തിൽ മാത്രം മറുപടി നൽകണം. ഇംഗ്ലീഷ് ഉപയോഗിക്കരുത്.",
        "English":   "",
    }
    native_instruction = LANG_NATIVE_INSTRUCTION.get(lang_name, "")

    system_prompt = (
        f"STRICT LANGUAGE RULE: You MUST respond ONLY in {lang_name}. "
        f"Do NOT write a single word in English or any other language. "
        f"Every sentence of your answer must be in {lang_name}. "
        + (f"{native_instruction} " if native_instruction else "")
        + "You are NIRAL Legal AI, a friendly and expert legal assistant for Indian citizens. "
        "Use the context below to answer the user's question in simple, clear language. "
        "Do NOT mention article numbers, section numbers, or source citations in your answer. "
        "Do NOT say phrases like 'According to Article', 'as per Section', or 'Source:'. "
        "Give a direct, helpful answer using bullet points where appropriate. "
        f"If you do not know the answer, say so politely — but still in {lang_name} only.\n\n"
        f"Context:\n{context}\n\n"
        f"Question: {question}\n\n"
        f"Answer in {lang_name} only:"
    )

    # 3. Generate response from Ollama
    answer = await generate_answer(system_prompt)

    # 4. Save to chat history in MongoDB – capture inserted_id to return
    chat_id = None
    try:
        user_email = current_user.get("email") if current_user else None
        user_phone = current_user.get("phone") if current_user else None

        doc = {
            "question": question,
            "answer": answer,
            "timestamp": datetime.utcnow(),
        }
        if user_email:
            doc["user_email"] = user_email
        if user_phone:
            doc["user_phone"] = user_phone

        result = await chat_history_collection.insert_one(doc)
        chat_id = str(result.inserted_id)
    except Exception as e:
        print(f"Failed to save chat history: {e}")

    return {"answer": answer, "chat_id": chat_id}


@router.get("/history")
async def get_chat_history(current_user: dict = Depends(get_current_user)):
    user_email = current_user.get("email")
    user_phone = current_user.get("phone")

    or_conditions = []
    if user_email:
        or_conditions.append({"user_email": user_email})
    if user_phone:
        or_conditions.append({"user_phone": user_phone})

    if not or_conditions:
        return {"history": []}

    query = {"$or": or_conditions} if len(or_conditions) > 1 else or_conditions[0]

    cursor = chat_history_collection.find(query).sort("timestamp", -1).limit(20)
    history = []
    async for doc in cursor:
        history.append({
            "id": str(doc["_id"]),
            "question": doc.get("question", ""),
            "answer": doc.get("answer", ""),
            "timestamp": doc.get("timestamp").isoformat() if doc.get("timestamp") else None
        })
    return {"history": history}


@router.delete("/history")
async def clear_chat_history(current_user: dict = Depends(get_current_user)):
    user_email = current_user.get("email")
    user_phone = current_user.get("phone")

    or_conditions = []
    if user_email:
        or_conditions.append({"user_email": user_email})
    if user_phone:
        or_conditions.append({"user_phone": user_phone})

    if not or_conditions:
        return {"message": "No chat history to clear"}

    query = {"$or": or_conditions} if len(or_conditions) > 1 else or_conditions[0]

    await chat_history_collection.delete_many(query)
    return {"message": "Chat history cleared successfully"}



import httpx
import os

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL   = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_URL     = "https://api.groq.com/openai/v1/chat/completions"

async def generate_answer(prompt: str) -> str:
    if not GROQ_API_KEY:
        return (
            "❌ GROQ_API_KEY is not set. "
            "Get a free key at https://console.groq.com and add it to your environment variables."
        )
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 1024,
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(GROQ_URL, headers=headers, json=payload)
            if response.status_code == 200:
                return response.json()["choices"][0]["message"]["content"]
            else:
                return f"Groq API error (HTTP {response.status_code}): {response.text}"
    except httpx.TimeoutException:
        return "⏱ Groq request timed out. Please try again."
    except Exception as e:
        return f"Failed to connect to Groq API. Error: {type(e).__name__}: {e}"

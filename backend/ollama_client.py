import httpx
import os

OLLAMA_URL   = os.getenv("OLLAMA_URL",   "http://127.0.0.1:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "niral-legal")   # custom model trained on Indian legal data

async def generate_answer(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False
    }
    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            response = await client.post(OLLAMA_URL, json=payload)
            if response.status_code == 200:
                return response.json().get("response", "No response content.")
            else:
                return f"Ollama server error (HTTP {response.status_code}): {response.text}"
    except httpx.ConnectError:
        return (
            "❌ Cannot reach Ollama server at http://127.0.0.1:11434\n\n"
            "Fix: Open a NEW terminal and run:  ollama serve\n"
            "Then try your question again."
        )
    except httpx.TimeoutException:
        return (
            "⏱ Ollama request timed out (>300s). "
            "The model may be overloaded — please wait a moment and retry."
        )
    except Exception as e:
        return f"Failed to connect to local Ollama server. Error: {type(e).__name__}: {e}"

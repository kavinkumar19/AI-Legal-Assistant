from dotenv import load_dotenv
load_dotenv()  # Load .env before any other imports that read os.getenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import auth
import chat
import upload

app = FastAPI(title="NIRAL Legal AI Backend")

# Enable CORS for the frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this to your frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(auth.router,   tags=["Authentication"])
app.include_router(chat.router,   tags=["Chat"])
app.include_router(upload.router, tags=["Upload"])

@app.get("/")
def read_root():
    return {"message": "Welcome to NIRAL Legal AI Backend API"}

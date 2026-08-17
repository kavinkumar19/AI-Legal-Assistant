from pydantic import BaseModel, EmailStr
from typing import Optional, List

class UserRegister(BaseModel):
    name: str
    email: Optional[str] = None
    phone: str
    password: str

class UserLogin(BaseModel):
    email_or_phone: str
    password: str

class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    password: Optional[str] = None

class ChatQuery(BaseModel):
    question: str
    language: Optional[str] = "en-IN"   # e.g. "en-IN", "ml-IN", "hi-IN", "ta-IN"

class MessageModel(BaseModel):
    sender: str
    text: str

class ChangePassword(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str

# ── Forgot Password models ─────────────────────────────────────────────────────

class ForgotPasswordEmailRequest(BaseModel):
    email: EmailStr

class ForgotPasswordResetWithToken(BaseModel):
    token: str
    new_password: str
    confirm_password: str


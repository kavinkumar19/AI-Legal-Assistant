
import bcrypt
from datetime import datetime, timedelta
from typing import Optional
import os
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from models import UserRegister, UserLogin, UserUpdate, ChangePassword, ForgotPasswordEmailRequest, ForgotPasswordResetWithToken
import secrets
from database import users_collection

router = APIRouter()

SECRET_KEY = os.getenv("SECRET_KEY", "SUPER_SECRET_LEGAL_AI_KEY_NIRAL")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="login", auto_error=False)

# ---------------------------------------------------------------------------
# Password helpers
# ---------------------------------------------------------------------------

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))

def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def validate_password_strength(password: str) -> None:
    """
    Validates that password is provided and non-empty.
    Allows any password format for a user-friendly experience.
    """
    if not password or len(password.strip()) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password cannot be empty."
        )

# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# ---------------------------------------------------------------------------
# Auth dependency
# ---------------------------------------------------------------------------

async def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = await users_collection.find_one({
        "$or": [
            {"email": email},
            {"phone": email}
        ]
    })
    if user is None:
        raise credentials_exception
    return user


async def get_optional_current_user(token: Optional[str] = Depends(oauth2_scheme_optional)) -> Optional[dict]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if not email:
            return None
        user = await users_collection.find_one({
            "$or": [
                {"email": email},
                {"phone": email}
            ]
        })
        return user
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/register")
async def register(user_data: UserRegister):
    # Validate password
    validate_password_strength(user_data.password)

    # Check for duplicate email only when email is provided
    if user_data.email:
        existing_user = await users_collection.find_one({"email": user_data.email})
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already registered")

    hashed_password = get_password_hash(user_data.password)
    user_dict = {
        "name": user_data.name,
        "email": user_data.email or "",
        "phone": user_data.phone,
        "password": hashed_password,
        "created_at": datetime.utcnow()
    }
    await users_collection.insert_one(user_dict)
    return {"message": "User registered successfully"}


@router.post("/login")
async def login(user_data: UserLogin):
    # Look up user by email or phone
    user = await users_collection.find_one({
        "$or": [
            {"email": user_data.email_or_phone},
            {"phone": user_data.email_or_phone}
        ]
    })

    if not user:
        raise HTTPException(status_code=400, detail="Invalid Email/Phone or Password")

    # Verify the password against the stored hash
    if not verify_password(user_data.password, user["password"]):
        raise HTTPException(status_code=400, detail="Invalid Email/Phone or Password")

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    # Use email as subject if available, otherwise fall back to phone
    token_subject = user.get("email") or user.get("phone", "")
    access_token = create_access_token(
        data={"sub": token_subject}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/get-profile")
async def get_profile(current_user: dict = Depends(get_current_user)):
    return {
        "name": current_user.get("name", ""),
        "email": current_user.get("email", ""),
        "phone": current_user.get("phone", "")
    }


@router.post("/update-profile")
async def update_profile(update_data: UserUpdate, current_user: dict = Depends(get_current_user)):
    update_dict = {}
    if update_data.name is not None:
        update_dict["name"] = update_data.name
    if update_data.phone is not None:
        update_dict["phone"] = update_data.phone

    # Password update via update-profile is no longer accepted here.
    # Use /change-password instead.

    if update_data.email is not None and update_data.email != current_user["email"]:
        existing = await users_collection.find_one({"email": update_data.email})
        if existing and str(existing["_id"]) != str(current_user["_id"]):
            raise HTTPException(status_code=400, detail="Email already in use")
        update_dict["email"] = update_data.email

    if not update_dict:
        return {
            "message": "No changes made",
            "name": current_user["name"],
            "email": current_user["email"],
            "phone": current_user.get("phone", "")
        }

    await users_collection.update_one(
        {"_id": current_user["_id"]},
        {"$set": update_dict}
    )

    return {
        "message": "Profile updated successfully",
        "name": update_data.name or current_user["name"],
        "email": update_data.email or current_user["email"],
        "phone": update_data.phone or current_user.get("phone", "")
    }


@router.post("/change-password")
async def change_password(
    data: ChangePassword,
    current_user: dict = Depends(get_current_user)
):
    # 1. Verify current password
    if not verify_password(data.current_password, current_user["password"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    # 2. Ensure new password and confirm password match
    if data.new_password != data.confirm_password:
        raise HTTPException(status_code=400, detail="New password and confirm password do not match")

    # 3. Enforce password strength policy
    validate_password_strength(data.new_password)

    # 4. Prevent reuse of current password
    if verify_password(data.new_password, current_user["password"]):
        raise HTTPException(status_code=400, detail="New password must be different from the current password")

    # 5. Hash and save the new password
    new_hash = get_password_hash(data.new_password)
    await users_collection.update_one(
        {"_id": current_user["_id"]},
        {"$set": {"password": new_hash}}
    )

    return {"message": "Password changed successfully"}


# ---------------------------------------------------------------------------
# Forgot Password — Email Recovery (Simulated)
# ---------------------------------------------------------------------------

@router.post("/forgot-password/send-link")
async def forgot_send_link(data: ForgotPasswordEmailRequest):
    """Step 1: Check if email exists, generate token, return it (simulating email sent)."""
    user = await users_collection.find_one({"email": data.email})
    
    if not user:
        # Prevent email enumeration by returning a generic success message
        return {"message": "If that email is in our system, a recovery link has been sent."}

    # Generate a secure random token
    reset_token = secrets.token_urlsafe(32)
    # Set expiration time (e.g., 1 hour from now)
    expires_at = datetime.utcnow() + timedelta(hours=1)

    await users_collection.update_one(
        {"_id": user["_id"]},
        {"$set": {
            "reset_token": reset_token,
            "reset_token_expires": expires_at
        }}
    )

    # In a real app, send an email here instead of returning the token in the response
    return {
        "message": "If that email is in our system, a recovery link has been sent.",
        "dev_token": reset_token
    }


@router.post("/forgot-password/reset-with-token")
async def forgot_reset_with_token(data: ForgotPasswordResetWithToken):
    """Step 2: Reset the password using the token."""
    if data.new_password != data.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")
    validate_password_strength(data.new_password)

    user = await users_collection.find_one({
        "reset_token": data.token,
        "reset_token_expires": {"$gt": datetime.utcnow()}
    })

    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    new_hash = get_password_hash(data.new_password)
    
    # Update password and remove token fields
    await users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$set": {"password": new_hash},
            "$unset": {"reset_token": "", "reset_token_expires": ""}
        }
    )
    
    return {"message": "Password reset successfully"}


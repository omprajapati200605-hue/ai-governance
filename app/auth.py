import hashlib, hmac, os
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .config import APP_SECRET, TOKEN_MINUTES
from .db import get_db
from .models import User
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")

def hash_pw(p: str) -> str:
    salt = os.urandom(16); h = hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"
def verify_pw(p: str, stored: str) -> bool:
    try: _, s, h = stored.split("$")
    except ValueError: return False
    return hmac.compare_digest(hashlib.scrypt(p.encode(), salt=bytes.fromhex(s), n=2**14, r=8, p=1).hex(), h)
def make_token(user_id: int) -> str:
    return jwt.encode({"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)}, APP_SECRET, "HS256")
def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    try: uid = int(jwt.decode(token, APP_SECRET, algorithms=["HS256"])["sub"])
    except Exception: raise HTTPException(401, "Invalid or expired token")
    u = db.get(User, uid)
    if not u or not u.is_active: raise HTTPException(401, "User disabled")
    return u

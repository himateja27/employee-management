import os
import secrets
from time import monotonic

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr


router = APIRouter()
COOKIE_NAME = "__Host-employee_session"
SESSION_LIFETIME = 60 * 60
sessions: dict[str, float] = {}
load_dotenv()


class SignIn(BaseModel):
    password: SecretStr


def require_write_header(request: Request) -> None:
    # Cross-origin browsers need a successful CORS preflight to send this header.
    if request.headers.get("X-Employee-Request") != "1":
        raise HTTPException(status_code=403, detail="Invalid request")


async def require_session(request: Request) -> None:
    token = request.cookies.get(COOKIE_NAME, "")
    expires_at = sessions.get(token, 0)
    if expires_at <= monotonic():
        sessions.pop(token, None)
        raise HTTPException(status_code=401, detail="Sign in required")
    if request.method in {"POST", "PATCH", "DELETE"}:
        require_write_header(request)


@router.post("/session", status_code=204)
async def sign_in(data: SignIn, request: Request, response: Response):
    require_write_header(request)
    password = os.environ.get("EMPLOYEE_ADMIN_PASSWORD", "")
    if not 32 <= len(password) <= 256:
        raise HTTPException(status_code=503, detail="Employee sign-in is unavailable")
    if not secrets.compare_digest(data.password.get_secret_value().encode(), password.encode()):
        raise HTTPException(status_code=401, detail="Invalid password")

    now = monotonic()
    for token, expires_at in list(sessions.items()):
        if expires_at <= now:
            del sessions[token]
    sessions.pop(request.cookies.get(COOKIE_NAME, ""), None)
    token = secrets.token_urlsafe(32)
    sessions[token] = now + SESSION_LIFETIME
    response.set_cookie(COOKIE_NAME, token, secure=True, httponly=True, samesite="strict")


@router.get("/session", status_code=204, dependencies=[Depends(require_session)])
async def check_session():
    pass


@router.delete("/session", status_code=204, dependencies=[Depends(require_session)])
async def sign_out(request: Request, response: Response):
    sessions.pop(request.cookies.get(COOKIE_NAME, ""), None)
    response.delete_cookie(COOKIE_NAME, secure=True, httponly=True, samesite="strict")

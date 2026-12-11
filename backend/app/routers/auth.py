from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from app.repositories.app_repo import AppRepository
from app.routers.deps import get_app_repo
from app.schemas.auth import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    Token,
    UserLogin,
    UserOut,
    UserRegister,
)
from app.security import (
    create_access_token,
    generate_random_token,
    get_password_hash,
    verify_password,
)
from app.services.email_service import send_password_reset_email, send_verification_email

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_out(item: dict) -> UserOut:
    return UserOut(
        id=item["user_id"],
        user_id=item["user_id"],
        username=item["username"],
        email=item["email"],
        is_active=bool(item.get("is_active", False)),
        is_verified=bool(item.get("is_verified", False)),
        is_superuser=bool(item.get("is_superuser", False)),
        verification_sent_at=item.get("verification_sent_at"),
        created_at=item.get("created_at", ""),
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, repo: AppRepository = Depends(get_app_repo)):
    if repo.get_user_by_email(payload.email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    if repo.get_user_by_identifier(payload.username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")

    verify_token = generate_random_token()
    user = repo.create_user(
        username=payload.username,
        email=payload.email,
        password=payload.password,
        is_active=False,
        is_verified=False,
        is_superuser=False,
        verification_token=verify_token,
    )
    send_verification_email(user["email"], user["username"], verify_token)
    return _to_user_out(user)


@router.get("/verify-email", response_class=HTMLResponse)
def verify_email(token: str = Query(...), repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_token("verification_token", token)
    if not user:
        return HTMLResponse("<h3>Invalid or expired verification link.</h3>", status_code=400)
    repo.update_user(
        user["email"],
        {"is_active": True, "is_verified": True, "verification_token": None},
    )
    return HTMLResponse("<h3>Email verified successfully. You can now log in to BLE Sense.</h3>")


@router.post("/login", response_model=Token)
async def login(request: Request, repo: AppRepository = Depends(get_app_repo)):
    """Support both JSON {identifier, password} and OAuth2 form-urlencoded {username, password}."""
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
        form = await request.form()
        identifier = str(form.get("username") or form.get("identifier") or "")
        password = str(form.get("password") or "")
    else:
        body = await request.json()
        parsed = UserLogin(**body)
        identifier = parsed.identifier
        password = parsed.password

    user = repo.get_user_by_identifier(identifier)
    if not user or not verify_password(password, user.get("hashed_password", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.get("is_verified") or not user.get("is_active"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account not verified or inactive")

    access_token = create_access_token({"sub": user["email"], "uid": user["user_id"]})
    return Token(access_token=access_token, user=_to_user_out(user))


@router.get("/verification-status")
def verification_status(email: str = Query(...), repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {
        "is_verified": bool(user.get("is_verified", False)),
        "verification_sent_at": user.get("verification_sent_at"),
    }


@router.post("/resend-verification")
def resend_verification(payload: ForgotPasswordRequest, repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_email(payload.email)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.get("is_verified"):
        return {"message": "Account is already verified."}
    verify_token = generate_random_token()
    sent_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    repo.update_user(
        user["email"],
        {"verification_token": verify_token, "verification_sent_at": sent_at},
    )
    send_verification_email(user["email"], user["username"], verify_token)
    return {"message": "Verification email resent successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_email(payload.email)
    if user:
        reset_token = generate_random_token()
        repo.update_user(user["email"], {"reset_token": reset_token})
        send_password_reset_email(user["email"], user["username"], reset_token)
    return {"message": "If an account exists for that email, a reset link has been sent."}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_token("reset_token", payload.token)
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")
    repo.update_user(
        user["email"],
        {"hashed_password": get_password_hash(payload.new_password), "reset_token": None},
    )
    return {"message": "Password reset successfully."}

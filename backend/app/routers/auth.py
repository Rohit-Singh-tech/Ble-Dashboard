from datetime import datetime, timezone
import hashlib
import json
import secrets
import time
from typing import Any, Optional
import urllib.error
import urllib.parse
import urllib.request
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from app.config import settings
from app.repositories.app_repo import AppRepository
from app.routers.deps import get_app_repo
from app.schemas.auth import (
    ForgotPasswordRequest,
    GoogleLoginRequest,
    ResetPasswordRequest,
    Token,
    UserLogin,
    UserOut,
    UserRegister,
    VerifyResetOtpRequest,
    VerifySignupOtpRequest,
)
from app.security import (
    create_access_token,
    generate_random_token,
    get_password_hash,
    verify_password,
)
from app.services.email_service import (
    send_password_reset_otp_email,
    send_signup_otp_email,
    send_verification_email,
)

OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5


def _hash_otp(email: str, otp: str) -> str:
    """Create a salted SHA-256 digest for an email verification OTP."""
    raw = f"{email.strip().lower()}:{otp.strip()}:{settings.JWT_SECRET_KEY}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _validate_otp_attempt(
    email: str,
    otp_input: str,
    expected_hash: Optional[str],
    expires_at: Any,
    attempts: Any,
    on_invalid,
) -> None:
    """Validate a 6-digit OTP against expiration, max attempts, and stored digest."""
    otp = otp_input.strip()
    if not otp.isdigit() or len(otp) != 6:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP must be a 6-digit code")

    if not expected_hash:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OTP")

    if int(time.time()) > int(expires_at or 0):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired. Please request a new OTP.")

    attempt_count = int(attempts or 0)
    if attempt_count >= OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Too many invalid OTP attempts. Please request a new OTP.",
        )

    if not secrets.compare_digest(expected_hash, _hash_otp(email, otp)):
        on_invalid(attempt_count + 1)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code")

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


def _derive_unique_username(repo: AppRepository, desired: str, email: str) -> str:
    base = (desired or "").strip() or email.split("@")[0]
    base = base[:44]
    if not repo.get_user_by_identifier(base):
        return base
    return f"{base}_{uuid.uuid4().hex[:5]}"


def _verify_google_token(credential: Optional[str] = None, access_token: Optional[str] = None) -> dict:
    """Verify a Google ID token or OAuth access token directly against Google endpoints."""
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured on the server",
        )

    try:
        if credential:
            url = f"https://oauth2.googleapis.com/tokeninfo?id_token={urllib.parse.quote(credential)}"
            with urllib.request.urlopen(url, timeout=8) as resp:
                info = json.loads(resp.read().decode("utf-8"))
            if info.get("aud") != settings.GOOGLE_CLIENT_ID:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google client audience")
            if str(info.get("email_verified", "")).lower() != "true":
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google email is not verified")
            return {
                "email": info.get("email"),
                "name": info.get("name") or (info.get("email") or "").split("@")[0],
            }

        if access_token:
            tokeninfo_url = f"https://oauth2.googleapis.com/tokeninfo?access_token={urllib.parse.quote(access_token)}"
            with urllib.request.urlopen(tokeninfo_url, timeout=8) as resp:
                token_info = json.loads(resp.read().decode("utf-8"))
            aud = token_info.get("aud") or token_info.get("azp")
            if aud != settings.GOOGLE_CLIENT_ID:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google client audience")

            req = urllib.request.Request(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                profile = json.loads(resp.read().decode("utf-8"))
            if not profile.get("email_verified"):
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google email is not verified")
            return {
                "email": profile.get("email"),
                "name": profile.get("name") or (profile.get("email") or "").split("@")[0],
            }
    except HTTPException:
        raise
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Google authentication failed: {exc}")

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing Google credential or access_token")


@router.get("/config")
def get_auth_config():
    """Public auth configuration for the login screen (exposes non-secret Google Client ID)."""
    return {
        "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
        "google_client_id": settings.GOOGLE_CLIENT_ID or None,
    }


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, repo: AppRepository = Depends(get_app_repo)):
    if repo.get_user_by_email(payload.email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    if payload.username:
        if repo.get_user_by_identifier(payload.username):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")
        username = payload.username.strip()
    else:
        username = _derive_unique_username(repo, payload.email.split("@")[0], payload.email)

    user = repo.create_user(
        username=username,
        email=payload.email,
        password=payload.password,
        is_active=True,
        is_verified=True,
        is_superuser=False,
        verification_token=None,
        auth_provider="local",
    )
    return _to_user_out(user)


@router.post("/register/send-otp")
def send_signup_otp(payload: UserRegister, repo: AppRepository = Depends(get_app_repo)):
    """Send a 6-digit OTP to verify email before creating a new user record."""
    email = payload.email.strip().lower()
    if repo.get_user_by_email(email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    explicit_username = (payload.username or "").strip()
    if explicit_username and repo.get_user_by_identifier(explicit_username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")

    desired_username = explicit_username or email.split("@")[0][:44]
    otp = f"{secrets.randbelow(1000000):06d}"
    repo.save_pending_signup(
        email=email,
        username=desired_username,
        has_explicit_username=bool(explicit_username),
        hashed_password=get_password_hash(payload.password),
        otp_hash=_hash_otp(email, otp),
        expires_at=int(time.time()) + OTP_TTL_SECONDS,
    )
    if not send_signup_otp_email(email, desired_username, otp):
        repo.delete_pending_signup(email)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to send verification OTP email. Please try again later.",
        )
    return {"message": f"Verification OTP sent to {email}.", "email": email}


@router.post("/register/verify-otp", response_model=Token, status_code=status.HTTP_201_CREATED)
def verify_signup_otp(payload: VerifySignupOtpRequest, repo: AppRepository = Depends(get_app_repo)):
    """Verify the signup OTP and create the new user account only after OTP validation succeeds."""
    email = payload.email.strip().lower()
    if repo.get_user_by_email(email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    pending = repo.get_pending_signup(email)
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending signup found for this email. Please submit the sign-up form again.",
        )

    _validate_otp_attempt(
        email=email,
        otp_input=payload.otp,
        expected_hash=pending.get("otp_hash"),
        expires_at=pending.get("expires_at"),
        attempts=pending.get("attempts"),
        on_invalid=lambda next_count: repo.increment_pending_signup_attempts(email, next_count),
    )

    desired_username = pending.get("username") or email.split("@")[0]
    if pending.get("has_explicit_username"):
        if repo.get_user_by_identifier(desired_username):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")
        username = desired_username
    else:
        username = _derive_unique_username(repo, desired_username, email)

    user = repo.create_user(
        username=username,
        email=email,
        password="",
        hashed_password=pending["hashed_password"],
        is_active=True,
        is_verified=True,
        is_superuser=False,
        verification_token=None,
        auth_provider="local",
    )
    repo.delete_pending_signup(email)
    access_token = create_access_token(data={"sub": user["email"]})
    return Token(access_token=access_token, user=_to_user_out(user))


@router.post("/google", response_model=Token)
def google_login(payload: GoogleLoginRequest, repo: AppRepository = Depends(get_app_repo)):
    """Authenticate or auto-register a normal user using a verified Google/Gmail token."""
    profile = _verify_google_token(credential=payload.credential, access_token=payload.access_token)
    email = (profile.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google account email unavailable")

    user = repo.get_user_by_email(email)
    if not user:
        username = _derive_unique_username(repo, profile.get("name") or "", email)
        user = repo.create_user(
            username=username,
            email=email,
            password=generate_random_token(),
            is_active=True,
            is_verified=True,
            is_superuser=False,
            verification_token=None,
            auth_provider="google",
        )
    elif not user.get("is_active") or not user.get("is_verified"):
        user = repo.update_user(
            email,
            {"is_active": True, "is_verified": True, "verification_token": None},
        )

    access_token = create_access_token({"sub": user["email"], "uid": user["user_id"]})
    return Token(access_token=access_token, user=_to_user_out(user))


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
    if not send_verification_email(user["email"], user["username"], verify_token):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to send verification email. Please try again later.",
        )
    return {"message": "Verification email resent successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_email(payload.email.strip().lower())
    if user:
        otp = f"{secrets.randbelow(1000000):06d}"
        repo.update_user(
            user["email"],
            {
                "reset_otp_hash": _hash_otp(user["email"], otp),
                "reset_otp_expires_at": int(time.time()) + OTP_TTL_SECONDS,
                "reset_otp_attempts": 0,
                "reset_token": None,
                "reset_token_expires_at": None,
            },
        )
        if not send_password_reset_otp_email(user["email"], user.get("username", user["email"]), otp):
            repo.update_user(
                user["email"],
                {
                    "reset_otp_hash": None,
                    "reset_otp_expires_at": None,
                    "reset_otp_attempts": 0,
                },
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to send password reset OTP email. Please try again later.",
            )
    return {"message": "If an account exists for that email, a 6-digit OTP has been sent."}


@router.post("/verify-reset-otp")
def verify_reset_otp(payload: VerifyResetOtpRequest, repo: AppRepository = Depends(get_app_repo)):
    email = payload.email.strip().lower()
    user = repo.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OTP")

    _validate_otp_attempt(
        email=user["email"],
        otp_input=payload.otp,
        expected_hash=user.get("reset_otp_hash"),
        expires_at=user.get("reset_otp_expires_at"),
        attempts=user.get("reset_otp_attempts"),
        on_invalid=lambda next_count: repo.update_user(user["email"], {"reset_otp_attempts": next_count}),
    )

    reset_token = generate_random_token()
    repo.update_user(
        user["email"],
        {
            "reset_token": reset_token,
            "reset_token_expires_at": int(time.time()) + OTP_TTL_SECONDS,
            "reset_otp_hash": None,
            "reset_otp_expires_at": None,
            "reset_otp_attempts": 0,
        },
    )
    return {"verified": True, "reset_token": reset_token, "message": "OTP verified successfully."}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, repo: AppRepository = Depends(get_app_repo)):
    user = repo.get_user_by_token("reset_token", payload.token)
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")
    token_expires_at = user.get("reset_token_expires_at")
    if token_expires_at is not None and int(time.time()) > int(token_expires_at):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset session has expired. Please verify a new OTP.",
        )
    repo.update_user(
        user["email"],
        {
            "hashed_password": get_password_hash(payload.new_password),
            "reset_token": None,
            "reset_token_expires_at": None,
            "reset_otp_hash": None,
            "reset_otp_expires_at": None,
            "reset_otp_attempts": 0,
            "is_active": True,
            "is_verified": True,
        },
    )
    return {"message": "Password reset successfully."}

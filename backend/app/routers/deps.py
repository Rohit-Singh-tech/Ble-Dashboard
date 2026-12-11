from typing import Optional
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.repositories.app_repo import AppRepository
from app.security import decode_access_token, verify_ingestion_api_key

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_app_repo() -> AppRepository:
    return AppRepository()


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    repo: AppRepository = Depends(get_app_repo),
):
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = repo.get_user_by_email(payload["sub"])
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user


def get_current_active_user(current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_active") or not current_user.get("is_verified"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive or email not verified",
        )
    return current_user


def get_current_active_superuser(current_user: dict = Depends(get_current_active_user)):
    if not current_user.get("is_superuser"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required",
        )
    return current_user


def require_ingestion_auth(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    token: Optional[str] = Depends(oauth2_scheme),
    repo: AppRepository = Depends(get_app_repo),
):
    """Allow device/mobile uploads via X-API-Key OR authenticated dashboard JWT."""
    if verify_ingestion_api_key(x_api_key):
        return {"auth_type": "api_key"}
    if token:
        user = get_current_active_user(get_current_user(token=token, repo=repo))
        return {"auth_type": "jwt", "user": user}
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing valid X-API-Key or Bearer token",
    )

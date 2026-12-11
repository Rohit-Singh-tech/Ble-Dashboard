from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from app.repositories.app_repo import AppRepository
from app.routers.auth import _to_user_out
from app.routers.deps import (
    get_app_repo,
    get_current_active_superuser,
    get_current_active_user,
)
from app.schemas.auth import ChangePasswordRequest, UserOut
from app.security import get_password_hash, verify_password

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserOut)
def read_me(current_user: dict = Depends(get_current_active_user)):
    return _to_user_out(current_user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: dict = Depends(get_current_active_user),
    repo: AppRepository = Depends(get_app_repo),
):
    if not verify_password(payload.old_password, current_user.get("hashed_password", "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect current password")
    repo.update_user(current_user["email"], {"hashed_password": get_password_hash(payload.new_password)})
    return {"message": "Password updated successfully"}


@router.get("/", response_model=List[UserOut])
def list_users(
    _: dict = Depends(get_current_active_superuser),
    repo: AppRepository = Depends(get_app_repo),
):
    return [_to_user_out(u) for u in repo.list_users()]


@router.post("/{user_id}/promote", response_model=UserOut)
def promote_user(
    user_id: str,
    _: dict = Depends(get_current_active_superuser),
    repo: AppRepository = Depends(get_app_repo),
):
    target = repo.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    updated = repo.update_user(target["email"], {"is_superuser": True})
    return _to_user_out(updated)


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    current_admin: dict = Depends(get_current_active_superuser),
    repo: AppRepository = Depends(get_app_repo),
):
    if current_admin.get("user_id") == user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete yourself")
    target = repo.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    repo.delete_user(target["email"])
    return {"status": "success", "message": f"Deleted user {target['username']}"}

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from app.repositories.app_repo import AppRepository
from app.routers.deps import (
    get_app_repo,
    get_current_active_superuser,
    get_current_active_user,
)
from app.schemas.registry import TagRegistryCreate, TagRegistryOut

router = APIRouter(prefix="/registry", tags=["Tag Registry"])


def _to_tag_out(item: dict) -> TagRegistryOut:
    return TagRegistryOut(
        device_id=item["device_id"],
        name=item["name"],
        breed=item.get("breed"),
        location=item.get("location"),
        weight=item.get("weight"),
        notes=item.get("notes"),
        created_by=item.get("created_by"),
        updated_by=item.get("updated_by"),
        created_at=item.get("created_at"),
        updated_at=item.get("updated_at"),
    )


@router.get("", response_model=List[TagRegistryOut])
def get_registry(
    _: dict = Depends(get_current_active_user),
    repo: AppRepository = Depends(get_app_repo),
):
    items = repo.list_tags()
    items.sort(key=lambda x: (0, int(x["device_id"])) if x["device_id"].isdigit() else (1, x["device_id"]))
    return [_to_tag_out(it) for it in items]


@router.post("", response_model=TagRegistryOut)
def upsert_registry(
    payload: TagRegistryCreate,
    current_admin: dict = Depends(get_current_active_superuser),
    repo: AppRepository = Depends(get_app_repo),
):
    saved = repo.upsert_tag(payload.model_dump(), actor_id=current_admin["user_id"])
    return _to_tag_out(saved)


@router.delete("/{device_id}")
def delete_registry_entry(
    device_id: str,
    _: dict = Depends(get_current_active_superuser),
    repo: AppRepository = Depends(get_app_repo),
):
    deleted = repo.delete_tag(device_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Registry entry for Device ID {device_id} not found",
        )
    return {"status": "success", "message": f"Deleted Device ID {device_id} from registry"}

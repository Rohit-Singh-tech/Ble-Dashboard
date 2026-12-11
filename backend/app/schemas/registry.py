from typing import Optional
from pydantic import BaseModel, Field


class TagRegistryCreate(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    breed: Optional[str] = None
    location: Optional[str] = None
    weight: Optional[str] = None
    notes: Optional[str] = None


class TagRegistryOut(BaseModel):
    device_id: str
    name: str
    breed: Optional[str] = None
    location: Optional[str] = None
    weight: Optional[str] = None
    notes: Optional[str] = None
    created_by: Optional[str] = None
    updated_by: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

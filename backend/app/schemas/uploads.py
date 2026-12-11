from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PresignUploadRequest(BaseModel):
    device_id: Optional[str] = "batch"
    app_id: Optional[str] = "BLE_Sense"
    content_type: str = "application/json"
    is_gzipped: bool = False
    ble_received_at: Optional[str] = None


class PresignUploadResponse(BaseModel):
    job_id: str
    upload_url: str
    s3_key: str
    expires_in: int = 900


class ExportRequest(BaseModel):
    device_id: Optional[str] = "All"
    app_id: Optional[str] = "All"
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    sort_order: str = Field("desc", pattern="^(asc|desc)$")
    mode: str = Field("points", pattern="^(points|headers)$")


class JobStatusOut(BaseModel):
    job_id: str
    job_type: str
    status: str
    created_at: str
    updated_at: Optional[str] = None
    s3_key: Optional[str] = None
    download_url: Optional[str] = None
    packet_count: Optional[int] = None
    error: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class PointOut(BaseModel):
    point_index: int
    x: int
    y: int
    z: int


class TelemetryHeaderOut(BaseModel):
    pk: str
    sk: str
    app_id: str
    device_id: str
    packet_id_num: int
    total_packets: int
    recorded_at: str
    uploaded_at: str
    points_count: int
    ts_source: Optional[str] = None
    s3_raw_key: Optional[str] = None
    points: Optional[List[PointOut]] = None

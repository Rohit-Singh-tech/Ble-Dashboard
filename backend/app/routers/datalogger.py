import json
import uuid
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from app.config import settings
from app.db.aws_clients import get_sqs_client
from app.repositories.app_repo import AppRepository
from app.repositories.telemetry_repo import TelemetryRepository
from app.routers.deps import (
    get_app_repo,
    get_current_active_superuser,
    get_current_active_user,
    require_ingestion_auth,
)
from app.routers.packets import enqueue_direct_ingest, get_telemetry_repo
from app.schemas.uploads import ExportRequest

router = APIRouter(prefix="/packets/datalogger", tags=["DataLogger Pipeline"])


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def ingest_datalogger_async(
    payload: Union[Dict[str, Any], List[Dict[str, Any]]],
    x_upload_time: Optional[str] = Header(default=None, alias="X-Upload-Time"),
    _: dict = Depends(require_ingestion_auth),
    app_repo: AppRepository = Depends(get_app_repo),
):
    """Queue raw DataLogger payload via S3 + SQS."""
    return enqueue_direct_ingest(payload, app_repo, x_upload_time=x_upload_time)


@router.get("/raw")
def get_raw_ingest_jobs(
    status_filter: Optional[str] = Query("All", alias="status"),
    search: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    sort_order: str = Query("desc", alias="sortOrder", pattern="^(asc|desc)$"),
    cursor: Optional[str] = Query(None),
    _: dict = Depends(get_current_active_user),
    app_repo: AppRepository = Depends(get_app_repo),
):
    """List raw ingestion jobs (QueueMonitor replacement)."""
    items, next_cursor = app_repo.list_jobs(
        job_type="INGEST",
        status_filter=status_filter,
        limit=limit,
        cursor=cursor,
        sort_order=sort_order,
    )
    formatted = [
        {
            "id": it["job_id"],
            "job_id": it["job_id"],
            "status": it.get("status", "pending"),
            "s3_key": it.get("s3_key"),
            "packet_count": it.get("packet_count"),
            "error": it.get("error"),
            "created_at": it.get("created_at"),
            "processed_at": it.get("updated_at") if it.get("status") == "processed" else None,
            "metadata": it.get("metadata") or {},
        }
        for it in items
    ]
    if search:
        q = search.lower()
        formatted = [
            it for it in formatted
            if q in it["job_id"].lower()
            or q in str(it.get("s3_key") or "").lower()
            or q in str(it.get("metadata", {}).get("device_id", "")).lower()
        ]
    return {
        "records": formatted,
        "next_cursor": next_cursor,
        "has_more": bool(next_cursor),
        "count": len(formatted),
    }


@router.post("/{job_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
def reprocess_ingest_job(
    job_id: str,
    _: dict = Depends(get_current_active_superuser),
    app_repo: AppRepository = Depends(get_app_repo),
):
    """Admin-only re-enqueue of a failed or pending S3 ingest job."""
    job = app_repo.get_job("INGEST", job_id)
    if not job or not job.get("s3_key"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingest job or S3 object not found")

    app_repo.update_job("INGEST", job_id, {"status": "pending", "error": None})
    if settings.INGEST_QUEUE_URL:
        get_sqs_client().send_message(
            QueueUrl=settings.INGEST_QUEUE_URL,
            MessageBody=json.dumps({"job_id": job_id, "s3_key": job["s3_key"]}),
        )
    return {"status": "accepted", "job_id": job_id, "message": "Re-enqueued for processing"}


@router.get("/processed")
def get_processed_headers(
    device_id: Optional[str] = Query("All", alias="deviceId"),
    start_time: Optional[str] = Query(None, alias="startTime"),
    end_time: Optional[str] = Query(None, alias="endTime"),
    limit: int = Query(10, ge=1, le=100),
    sort_order: str = Query("desc", alias="sortOrder", pattern="^(asc|desc)$"),
    cursor: Optional[str] = Query(None),
    include_points: bool = Query(False, alias="includePoints"),
    _: dict = Depends(get_current_active_user),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    """Fetch processed DataLogger headers with cursor pagination."""
    items, next_cursor = telemetry_repo.query_overview(
        device_id=device_id,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        sort_order=sort_order,
        cursor=cursor,
        include_points=include_points,
    )
    return {
        "records": items,
        "next_cursor": next_cursor,
        "has_more": bool(next_cursor),
        "count": len(items),
    }


@router.get("/detail")
def get_processed_packet_detail(
    device_id: str = Query(..., alias="deviceId"),
    sk: str = Query(...),
    _: dict = Depends(get_current_active_user),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    """Fetch a single DataLogger packet and unpack its 240-byte binary into 80 XYZ points."""
    item = telemetry_repo.get_packet(device_id=device_id, sk=sk, include_points=True)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DataLogger packet not found")
    return item


@router.post("/export", status_code=status.HTTP_202_ACCEPTED)
def request_async_csv_export(
    payload: ExportRequest,
    _: dict = Depends(get_current_active_user),
    app_repo: AppRepository = Depends(get_app_repo),
):
    """
    Trigger an asynchronous CSV export job. The export worker generates the CSV in S3
    and updates the job with a Presigned GET URL (poll /api/jobs/EXPORT/{job_id}).
    """
    job_id = str(uuid.uuid4())
    app_repo.create_job(
        job_type="EXPORT",
        status="pending",
        job_id=job_id,
        metadata=payload.model_dump(),
    )

    if settings.EXPORT_QUEUE_URL:
        get_sqs_client().send_message(
            QueueUrl=settings.EXPORT_QUEUE_URL,
            MessageBody=json.dumps({
                "job_id": job_id,
                **payload.model_dump(),
            }),
        )

    return {
        "status": "pending",
        "job_id": job_id,
        "poll_url": f"/api/jobs/EXPORT/{job_id}",
    }

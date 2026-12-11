import gzip
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from app.config import settings
from app.db.aws_clients import get_s3_client, get_sqs_client
from app.repositories.app_repo import AppRepository
from app.repositories.telemetry_repo import TelemetryRepository
from app.routers.deps import (
    get_app_repo,
    get_current_active_user,
    require_ingestion_auth,
)

router = APIRouter(prefix="/packets", tags=["Sensor Packets"])


def get_telemetry_repo() -> TelemetryRepository:
    return TelemetryRepository()


def enqueue_direct_ingest(
    payload: Union[Dict[str, Any], List[Dict[str, Any]]],
    app_repo: AppRepository,
    x_upload_time: Optional[str] = None,
) -> Dict[str, Any]:
    """Compress raw JSON payload -> S3, create INGEST job, and enqueue to SQS."""
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    s3_key = f"raw/direct/{now.strftime('%Y/%m/%d')}/{job_id}.json.gz"
    compressed = gzip.compress(json.dumps(payload).encode("utf-8"))

    s3 = get_s3_client()
    s3.put_object(
        Bucket=settings.DATA_BUCKET_NAME,
        Key=s3_key,
        Body=compressed,
        ContentType="application/json",
        ContentEncoding="gzip",
    )

    count_hint = len(payload) if isinstance(payload, list) else 1
    app_repo.create_job(
        job_type="INGEST",
        status="pending",
        s3_key=s3_key,
        job_id=job_id,
        metadata={
            "source": "direct_post",
            "count_hint": count_hint,
            "x_upload_time": x_upload_time,
        },
    )

    if settings.INGEST_QUEUE_URL:
        sqs = get_sqs_client()
        sqs.send_message(
            QueueUrl=settings.INGEST_QUEUE_URL,
            MessageBody=json.dumps({
                "job_id": job_id,
                "s3_key": s3_key,
                "uploaded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "x_upload_time": x_upload_time,
            }),
        )

    return {
        "status": "accepted",
        "message": "Payload stored in S3 and queued for asynchronous processing",
        "job_id": job_id,
        "s3_key": s3_key,
    }


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def ingest_packets(
    payload: Union[Dict[str, Any], List[Dict[str, Any]]],
    x_upload_time: Optional[str] = Header(default=None, alias="X-Upload-Time"),
    _: dict = Depends(require_ingestion_auth),
    app_repo: AppRepository = Depends(get_app_repo),
):
    """
    Fast timeout-free ingestion endpoint. Offloads payload directly to S3 + SQS
    and immediately returns 202 Accepted.
    """
    try:
        return enqueue_direct_ingest(payload, app_repo, x_upload_time=x_upload_time)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to enqueue packet payload: {exc}",
        )


@router.get("/devices", response_model=List[str])
def list_devices(
    _: dict = Depends(get_current_active_user),
    app_repo: AppRepository = Depends(get_app_repo),
):
    return app_repo.list_device_ids()


@router.get("")
def query_packets(
    device_id: Optional[str] = Query("All", alias="deviceId"),
    app_id: Optional[str] = Query("All", alias="appId"),
    start_time: Optional[str] = Query(None, alias="startTime"),
    end_time: Optional[str] = Query(None, alias="endTime"),
    search: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=200),
    sort_order: str = Query("desc", alias="sortOrder", pattern="^(asc|desc)$"),
    cursor: Optional[str] = Query(None),
    _: dict = Depends(get_current_active_user),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    """
    Cursor-paginated telemetry query for Overview and Analytics.
    Uses DayOverviewIndex for 'All' devices or PK=DEV#{id} for single device.
    """
    items, next_cursor = telemetry_repo.query_overview(
        device_id=device_id,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        sort_order=sort_order,
        cursor=cursor,
        include_points=False,
    )
    if app_id and app_id != "All":
        items = [it for it in items if it.get("app_id") == app_id]
    if search:
        q = search.lower()
        items = [
            it for it in items
            if q in str(it.get("device_id", "")).lower() or q in str(it.get("app_id", "")).lower()
        ]

    return {
        "records": items,
        "next_cursor": next_cursor,
        "has_more": bool(next_cursor),
        "count": len(items),
    }

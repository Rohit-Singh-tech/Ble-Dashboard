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


def _ensure_sources_backfilled(
    app_repo: AppRepository,
    telemetry_repo: TelemetryRepository,
) -> None:
    if app_repo.is_sources_backfilled():
        return
    apps, devs = telemetry_repo.discover_sources()
    if apps:
        app_repo.register_seen_apps(apps)
    if devs:
        app_repo.register_seen_devices(devs)
    app_repo.mark_sources_backfilled()


@router.get("/devices", response_model=List[str])
def list_devices(
    _: dict = Depends(get_current_active_user),
    app_repo: AppRepository = Depends(get_app_repo),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    _ensure_sources_backfilled(app_repo, telemetry_repo)
    return app_repo.list_device_ids()


@router.get("/apps", response_model=List[str])
def list_apps(
    _: dict = Depends(get_current_active_user),
    app_repo: AppRepository = Depends(get_app_repo),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    apps, _ = telemetry_repo.discover_sources()
    app_repo.sync_seen_apps(apps)
    return apps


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
    include_total: bool = Query(True, alias="includeTotal"),
    _: dict = Depends(get_current_active_user),
    telemetry_repo: TelemetryRepository = Depends(get_telemetry_repo),
):
    """
    Cursor-paginated telemetry query for Overview.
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
        app_id=app_id,
        search=search,
    )
    total_count = (
        telemetry_repo.count_overview(
            device_id=device_id,
            start_time=start_time,
            end_time=end_time,
            app_id=app_id,
            search=search,
        )
        if include_total
        else len(items)
    )

    return {
        "records": items,
        "next_cursor": next_cursor,
        "has_more": bool(next_cursor),
        "count": len(items),
        "total_count": total_count,
    }

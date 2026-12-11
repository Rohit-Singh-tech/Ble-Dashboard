import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from app.config import settings
from app.db.aws_clients import get_s3_client
from app.repositories.app_repo import AppRepository
from app.routers.deps import (
    get_app_repo,
    get_current_active_user,
    require_ingestion_auth,
)
from app.schemas.uploads import JobStatusOut, PresignUploadRequest, PresignUploadResponse

router = APIRouter(tags=["Uploads & Jobs"])


@router.post("/uploads/presign", response_model=PresignUploadResponse)
def create_presigned_upload(
    payload: PresignUploadRequest,
    _: dict = Depends(require_ingestion_auth),
    repo: AppRepository = Depends(get_app_repo),
):
    """
    Issue a direct-to-S3 Presigned PUT URL for massive BLE burst payloads (>10 MB).
    When the mobile app completes the PUT upload, S3 Event Notification automatically
    triggers the SQS ingest pipeline.
    """
    job_id = str(uuid.uuid4())
    today = datetime.now(timezone.utc).strftime("%Y/%m/%d")
    ext = "json.gz" if payload.is_gzipped else "json"
    safe_dev = (payload.device_id or "batch").replace("/", "_")
    s3_key = f"raw/presigned/{today}/{safe_dev}/{job_id}.{ext}"

    repo.create_job(
        job_type="INGEST",
        status="awaiting_upload",
        s3_key=s3_key,
        job_id=job_id,
        metadata={
            "app_id": payload.app_id,
            "device_id": safe_dev,
            "ble_received_at": payload.ble_received_at,
            "is_gzipped": payload.is_gzipped,
        },
    )

    s3 = get_s3_client()
    upload_url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": settings.DATA_BUCKET_NAME,
            "Key": s3_key,
            "ContentType": payload.content_type,
        },
        ExpiresIn=900,
    )
    return PresignUploadResponse(
        job_id=job_id,
        upload_url=upload_url,
        s3_key=s3_key,
        expires_in=900,
    )


@router.get("/jobs/{job_type}/{job_id}", response_model=JobStatusOut)
def get_job_status(
    job_type: str,
    job_id: str,
    _: dict = Depends(get_current_active_user),
    repo: AppRepository = Depends(get_app_repo),
):
    """Poll status for an INGEST or EXPORT background job."""
    normalized_type = job_type.upper()
    if normalized_type not in ("INGEST", "EXPORT"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="job_type must be INGEST or EXPORT")

    job = repo.get_job(normalized_type, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    return JobStatusOut(
        job_id=job["job_id"],
        job_type=job["job_type"],
        status=job["status"],
        created_at=job["created_at"],
        updated_at=job.get("updated_at"),
        s3_key=job.get("s3_key"),
        download_url=job.get("download_url"),
        packet_count=job.get("packet_count"),
        error=job.get("error"),
        metadata=job.get("metadata"),
    )

import csv
import gzip
import io
import json
import logging
import math
import os
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.config import settings
from app.db.aws_clients import get_s3_client
from app.repositories.app_repo import AppRepository
from app.repositories.telemetry_repo import TelemetryRepository
from app.utils.binary_codec import decode_payload_packets, parse_utc_timestamp, unpack_points_binary

logger = logging.getLogger("ingest_worker")
logger.setLevel(logging.INFO)


def _read_s3_json(bucket: str, key: str, s3_client=None) -> Any:
    s3 = s3_client or get_s3_client()
    obj = s3.get_object(Bucket=bucket, Key=key)
    raw_bytes = obj["Body"].read()
    # Handle gzip transparently via magic bytes, ContentEncoding, or .gz suffix
    if raw_bytes[:2] == b"\x1f\x8b" or key.endswith(".gz") or obj.get("ContentEncoding") == "gzip":
        raw_bytes = gzip.decompress(raw_bytes)
    return json.loads(raw_bytes.decode("utf-8"))


def _extract_job_targets(sqs_body: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    Normalize both direct SQS payloads ({job_id, s3_key}) and S3 Event Notifications
    wrapped inside SQS Records.
    """
    if "Records" in sqs_body and isinstance(sqs_body["Records"], list):
        targets = []
        for rec in sqs_body["Records"]:
            s3_info = rec.get("s3", {})
            bucket = s3_info.get("bucket", {}).get("name", settings.DATA_BUCKET_NAME)
            key = urllib.parse.unquote_plus(s3_info.get("object", {}).get("key", ""))
            if not key:
                continue
            filename = os.path.basename(key)
            job_id = filename.split(".")[0]
            targets.append({"bucket": bucket, "s3_key": key, "job_id": job_id})
        return targets

    if "s3_key" in sqs_body:
        return [{
            "bucket": sqs_body.get("bucket", settings.DATA_BUCKET_NAME),
            "s3_key": sqs_body["s3_key"],
            "job_id": sqs_body.get("job_id", os.path.basename(sqs_body["s3_key"]).split(".")[0]),
            "uploaded_at": sqs_body.get("uploaded_at"),
            "x_upload_time": sqs_body.get("x_upload_time"),
        }]

    return []


def _save_converted_xyz_csvs(
    bucket: str,
    job_id: str,
    records: List[Dict[str, Any]],
    s3_client=None,
) -> List[str]:
    """
    Save decoded X, Y, Z coordinates as human/analytics-ready CSV files in S3 under:
        converted/{YYYY}/{MM}/{DD}/device_{device_id}/{job_id}.csv
    """
    if not records:
        return []

    s3 = s3_client or get_s3_client()
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records:
        grouped.setdefault(str(rec["device_id"]), []).append(rec)

    saved_keys: List[str] = []
    for dev_id, dev_records in grouped.items():
        date_path = dev_records[0]["recorded_date"].replace("-", "/")
        conv_key = f"converted/{date_path}/device_{dev_id}/{job_id}.csv"

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "Device_ID",
            "Packet_ID",
            "Total_Packets",
            "Recorded_At_UTC",
            "Uploaded_At_UTC",
            "Point_Index",
            "X",
            "Y",
            "Z",
            "Magnitude",
        ])
        for rec in dev_records:
            pts = unpack_points_binary(rec["points_bin"])
            for pt in pts:
                x, y, z = pt["x"], pt["y"], pt["z"]
                mag = round(math.sqrt(x * x + y * y + z * z), 2)
                writer.writerow([
                    dev_id,
                    rec["packet_id_num"],
                    rec["total_packets"],
                    rec["recorded_at"],
                    rec["uploaded_at"],
                    pt["point_index"],
                    x,
                    y,
                    z,
                    mag,
                ])

        s3.put_object(
            Bucket=bucket,
            Key=conv_key,
            Body=buf.getvalue().encode("utf-8"),
            ContentType="text/csv; charset=utf-8",
        )
        saved_keys.append(conv_key)

    return saved_keys


def process_ingest_message(
    sqs_body: Dict[str, Any],
    app_repo: Optional[AppRepository] = None,
    telemetry_repo: Optional[TelemetryRepository] = None,
    s3_client=None,
) -> Dict[str, Any]:
    app_repo = app_repo or AppRepository()
    telemetry_repo = telemetry_repo or TelemetryRepository()
    targets = _extract_job_targets(sqs_body)
    if not targets:
        raise ValueError("Unrecognized SQS ingest message format")

    total_written = 0
    total_errors = 0

    for tgt in targets:
        job_id = tgt["job_id"]
        s3_key = tgt["s3_key"]
        bucket = tgt["bucket"]

        job_record = app_repo.get_job("INGEST", job_id)
        if not job_record:
            app_repo.create_job(job_type="INGEST", status="processing", s3_key=s3_key, job_id=job_id)
        else:
            app_repo.update_job("INGEST", job_id, {"status": "processing"})

        try:
            payload = _read_s3_json(bucket, s3_key, s3_client=s3_client)

            job_meta = (job_record or {}).get("metadata", {})
            presign_ble_ts = job_meta.get("ble_received_at")
            x_upload_ts = tgt.get("x_upload_time") or job_meta.get("x_upload_time")
            session_time = presign_ble_ts or x_upload_ts
            session_source = "presign_ble_received_at" if presign_ble_ts else "x_upload_time"

            uploaded_dt = parse_utc_timestamp(tgt.get("uploaded_at")) or datetime.now(timezone.utc)
            records, errors = decode_payload_packets(
                payload,
                uploaded_at=uploaded_dt,
                strict_tail=settings.STRICT_TAIL_CHECK,
                session_upload_time=session_time,
                session_time_source=session_source,
            )

            written = telemetry_repo.batch_write_packets(records, s3_raw_key=s3_key)
            converted_keys = _save_converted_xyz_csvs(bucket, job_id, records, s3_client=s3_client)
            app_repo.register_seen_devices([r["device_id"] for r in records])
            app_repo.register_seen_apps([r.get("app_id", "") for r in records])

            final_status = "processed" if written > 0 or not errors else "failed"
            updated_meta = {**job_meta, "converted_s3_keys": converted_keys}
            app_repo.update_job(
                "INGEST",
                job_id,
                {
                    "status": final_status,
                    "packet_count": written,
                    "metadata": updated_meta,
                    "error": json.dumps(errors[:5]) if errors else None,
                },
            )
            total_written += written
            total_errors += len(errors)
        except Exception as exc:
            logger.exception("Failed processing ingest job %s (%s)", job_id, s3_key)
            app_repo.update_job("INGEST", job_id, {"status": "failed", "error": str(exc)})
            raise

    return {"written": total_written, "errors": total_errors}


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """AWS Lambda SQS handler with partial batch failure reporting."""
    failures: List[Dict[str, str]] = []
    app_repo = AppRepository()
    telemetry_repo = TelemetryRepository()

    for record in event.get("Records", []):
        msg_id = record.get("messageId", "")
        try:
            body = json.loads(record["body"])
            process_ingest_message(body, app_repo=app_repo, telemetry_repo=telemetry_repo)
        except Exception:
            if msg_id:
                failures.append({"itemIdentifier": msg_id})

    return {"batchItemFailures": failures}

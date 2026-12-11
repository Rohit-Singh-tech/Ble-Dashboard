import csv
import io
import json
import logging
import math
from typing import Any, Dict, List, Optional
from app.config import settings
from app.db.aws_clients import get_s3_client
from app.repositories.app_repo import AppRepository
from app.repositories.telemetry_repo import TelemetryRepository

logger = logging.getLogger("export_worker")
logger.setLevel(logging.INFO)


def build_csv_bytes(
    telemetry_repo: TelemetryRepository,
    device_id: Optional[str] = "All",
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    sort_order: str = "desc",
    mode: str = "points",
    app_id: Optional[str] = "All",
) -> bytes:
    """Query DynamoDB telemetry items, unpack 240B binary XYZ points, and return CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    if mode == "points":
        writer.writerow([
            "Device_ID",
            "Packet_Sequence_Num",
            "Total_Packets",
            "Recorded_At_UTC",
            "Uploaded_At_UTC",
            "Point_Index",
            "X",
            "Y",
            "Z",
            "Magnitude",
        ])
    else:
        writer.writerow([
            "App_ID",
            "Device_ID",
            "Packet_Sequence_Num",
            "Total_Packets",
            "Recorded_At_UTC",
            "Uploaded_At_UTC",
            "Points_Count",
            "Timestamp_Source",
            "S3_Raw_Key",
        ])

    for hdr in telemetry_repo.iter_export_items(
        device_id=device_id,
        start_time=start_time,
        end_time=end_time,
        sort_order=sort_order,
        app_id=app_id,
    ):
        if mode == "points":
            for pt in hdr.get("points", []):
                x, y, z = pt["x"], pt["y"], pt["z"]
                mag = round(math.sqrt(x * x + y * y + z * z), 2)
                writer.writerow([
                    hdr["device_id"],
                    hdr["packet_id_num"],
                    hdr["total_packets"],
                    hdr["recorded_at"],
                    hdr["uploaded_at"],
                    pt["point_index"],
                    x,
                    y,
                    z,
                    mag,
                ])
        else:
            writer.writerow([
                hdr["app_id"],
                hdr["device_id"],
                hdr["packet_id_num"],
                hdr["total_packets"],
                hdr["recorded_at"],
                hdr["uploaded_at"],
                hdr["points_count"],
                hdr.get("ts_source") or "",
                hdr.get("s3_raw_key") or "",
            ])

    return buf.getvalue().encode("utf-8")


def process_export_message(
    msg: Dict[str, Any],
    app_repo: Optional[AppRepository] = None,
    telemetry_repo: Optional[TelemetryRepository] = None,
    s3_client=None,
) -> Dict[str, Any]:
    app_repo = app_repo or AppRepository()
    telemetry_repo = telemetry_repo or TelemetryRepository()
    s3 = s3_client or get_s3_client()

    job_id = msg["job_id"]
    app_repo.update_job("EXPORT", job_id, {"status": "processing"})

    try:
        csv_bytes = build_csv_bytes(
            telemetry_repo=telemetry_repo,
            device_id=msg.get("device_id", "All"),
            start_time=msg.get("start_time"),
            end_time=msg.get("end_time"),
            sort_order=msg.get("sort_order", "desc"),
            mode=msg.get("mode", "points"),
            app_id=msg.get("app_id", "All"),
        )
        s3_key = f"exports/{job_id}/ble_sense_export.csv"
        s3.put_object(
            Bucket=settings.DATA_BUCKET_NAME,
            Key=s3_key,
            Body=csv_bytes,
            ContentType="text/csv; charset=utf-8",
            ContentDisposition=f'attachment; filename="ble_sense_export_{job_id[:8]}.csv"',
        )
        download_url = s3.generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": settings.DATA_BUCKET_NAME, "Key": s3_key},
            ExpiresIn=900,
        )
        app_repo.update_job(
            "EXPORT",
            job_id,
            {"status": "completed", "s3_key": s3_key, "download_url": download_url},
        )
        return {"job_id": job_id, "s3_key": s3_key, "download_url": download_url}
    except Exception as exc:
        logger.exception("Export job %s failed", job_id)
        app_repo.update_job("EXPORT", job_id, {"status": "failed", "error": str(exc)})
        raise


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    failures: List[Dict[str, str]] = []
    app_repo = AppRepository()
    telemetry_repo = TelemetryRepository()

    for record in event.get("Records", []):
        msg_id = record.get("messageId", "")
        try:
            body = json.loads(record["body"])
            process_export_message(body, app_repo=app_repo, telemetry_repo=telemetry_repo)
        except Exception:
            if msg_id:
                failures.append({"itemIdentifier": msg_id})

    return {"batchItemFailures": failures}

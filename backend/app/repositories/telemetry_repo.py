import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from boto3.dynamodb.conditions import Attr, Key
from boto3.dynamodb.types import Binary
from app.config import settings
from app.db.aws_clients import get_telemetry_table
from app.utils.binary_codec import encode_246_hex, parse_utc_timestamp, unpack_points_binary


def _encode_cursor(obj: Optional[Dict[str, Any]]) -> Optional[str]:
    if not obj:
        return None
    return base64.urlsafe_b64encode(json.dumps(obj).encode("utf-8")).decode("utf-8")


def _decode_cursor(cursor: Optional[str]) -> Optional[Dict[str, Any]]:
    if not cursor:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode("utf-8")).decode("utf-8"))
    except Exception:
        return None


def _extract_bytes(val: Any) -> bytes:
    if isinstance(val, Binary):
        return bytes(val.value)
    if hasattr(val, "value"):
        return bytes(val.value)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return bytes(val)
    return b""


def _normalize_iso_utc(ts: Optional[str]) -> Optional[str]:
    if not ts:
        return None
    parsed = parse_utc_timestamp(ts)
    if parsed is not None:
        return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")
    return ts


def _build_day_buckets(
    start_time: Optional[str],
    end_time: Optional[str],
    sort_order: str,
    max_day_lookback: int,
) -> List[str]:
    now_utc = datetime.now(timezone.utc)
    end_dt = parse_utc_timestamp(end_time) or now_utc
    start_dt = parse_utc_timestamp(start_time) or (end_dt - timedelta(days=max_day_lookback - 1))

    days: List[str] = []
    curr = start_dt.date()
    end_date = end_dt.date()
    while curr <= end_date:
        days.append(curr.strftime("%Y-%m-%d"))
        curr += timedelta(days=1)

    if sort_order == "desc":
        days.reverse()
    return days


def _matches_item(item: Dict[str, Any], app_id: Optional[str], search: Optional[str]) -> bool:
    if app_id and app_id != "All" and item.get("app_id") != app_id:
        return False
    if search:
        q = search.lower()
        if q not in str(item.get("device_id", "")).lower() and q not in str(item.get("app_id", "")).lower():
            return False
    return True


def _format_header(item: Dict[str, Any], include_points: bool = False) -> Dict[str, Any]:
    points_raw = _extract_bytes(item.get("points_bin", b""))
    dev_id = item.get("device_id", "Unknown")
    pkt_num = int(item.get("packet_id_num", 0))
    tot_pkts = int(item.get("total_packets", 0))
    out = {
        "pk": item["PK"],
        "sk": item["SK"],
        "app_id": item.get("app_id", "Unknown"),
        "device_id": dev_id,
        "packet_id_num": pkt_num,
        "total_packets": tot_pkts,
        "recorded_at": item.get("recorded_at", ""),
        "uploaded_at": item.get("uploaded_at", ""),
        "points_count": int(item.get("points_count", len(points_raw) // 3)),
        "ts_source": item.get("ts_source"),
        "s3_raw_key": item.get("s3_raw_key"),
        "raw_data": encode_246_hex(dev_id, pkt_num, tot_pkts, points_raw) if points_raw else "",
    }
    if include_points:
        out["points"] = unpack_points_binary(points_raw)
    return out


class TelemetryRepository:
    """Repository for BleSense_Telemetry DynamoDB table (240B binary-packed packets + TTL)."""

    def __init__(self, table=None):
        self._table = table

    @property
    def table(self):
        return self._table or get_telemetry_table()

    def batch_write_packets(
        self,
        records: List[Dict[str, Any]],
        s3_raw_key: Optional[str] = None,
    ) -> int:
        """Write decoded packets into DynamoDB using 25-item batch_writer."""
        if not records:
            return 0
        ttl_epoch = int(time.time()) + settings.TELEMETRY_TTL_DAYS * 86400
        written = 0

        with self.table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
            for rec in records:
                dev_id = str(rec["device_id"])
                pkt_num = int(rec["packet_id_num"])
                recorded_at = rec["recorded_at"]
                recorded_date = rec["recorded_date"]

                sk = f"TS#{recorded_at}#{pkt_num:05d}"
                gsi1_sk = f"TS#{recorded_at}#DEV#{dev_id}#{pkt_num:05d}"

                item = {
                    "PK": f"DEV#{dev_id}",
                    "SK": sk,
                    "GSI1PK": f"DAY#{recorded_date}",
                    "GSI1SK": gsi1_sk,
                    "app_id": rec.get("app_id", "Unknown"),
                    "device_id": dev_id,
                    "packet_id_num": pkt_num,
                    "total_packets": int(rec.get("total_packets", 0)),
                    "recorded_at": recorded_at,
                    "uploaded_at": rec["uploaded_at"],
                    "ts_source": rec.get("ts_source", "cloud_uploaded_at"),
                    "points_bin": Binary(rec["points_bin"]),
                    "points_count": int(rec.get("points_count", len(rec["points_bin"]) // 3)),
                    "s3_raw_key": s3_raw_key,
                    "ttl": ttl_epoch,
                }
                batch.put_item(Item=item)
                written += 1

        return written

    def get_packet(self, device_id: str, sk: str, include_points: bool = True) -> Optional[Dict[str, Any]]:
        res = self.table.get_item(Key={"PK": f"DEV#{device_id}", "SK": sk})
        item = res.get("Item")
        if not item:
            return None
        return _format_header(item, include_points=include_points)

    def query_by_device(
        self,
        device_id: str,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        limit: int = 20,
        sort_order: str = "desc",
        cursor: Optional[str] = None,
        include_points: bool = False,
        app_id: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        start_iso = _normalize_iso_utc(start_time)
        end_iso = _normalize_iso_utc(end_time)
        pk = f"DEV#{device_id}"
        if start_iso and end_iso:
            kce = Key("PK").eq(pk) & Key("SK").between(f"TS#{start_iso}", f"TS#{end_iso}~")
        elif start_iso:
            kce = Key("PK").eq(pk) & Key("SK").gte(f"TS#{start_iso}")
        elif end_iso:
            kce = Key("PK").eq(pk) & Key("SK").lte(f"TS#{end_iso}~")
        else:
            kce = Key("PK").eq(pk)

        has_app_filter = bool(app_id and app_id != "All")
        has_search = bool(search)
        filter_expr = Attr("app_id").eq(app_id) if has_app_filter else None

        lek = _decode_cursor(cursor)
        collected: List[Dict[str, Any]] = []
        next_lek = None

        while len(collected) < limit:
            kwargs: Dict[str, Any] = {
                "KeyConditionExpression": kce,
                "ScanIndexForward": sort_order == "asc",
                "Limit": limit - len(collected),
            }
            if filter_expr is not None:
                kwargs["FilterExpression"] = filter_expr
            if lek:
                kwargs["ExclusiveStartKey"] = lek

            res = self.table.query(**kwargs)
            for it in res.get("Items", []):
                if not has_search or _matches_item(it, app_id=None, search=search):
                    collected.append(_format_header(it, include_points=include_points))

            next_lek = res.get("LastEvaluatedKey")
            if not next_lek:
                break
            lek = next_lek

        return collected, _encode_cursor(next_lek)

    def query_overview(
        self,
        device_id: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        limit: int = 20,
        sort_order: str = "desc",
        cursor: Optional[str] = None,
        include_points: bool = False,
        max_day_lookback: int = 90,
        app_id: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Query either a single device partition or walk UTC day-buckets via DayOverviewIndex.
        """
        if device_id and device_id != "All":
            return self.query_by_device(
                device_id=device_id,
                start_time=start_time,
                end_time=end_time,
                limit=limit,
                sort_order=sort_order,
                cursor=cursor,
                include_points=include_points,
                app_id=app_id,
                search=search,
            )

        start_iso = _normalize_iso_utc(start_time)
        end_iso = _normalize_iso_utc(end_time)
        days = _build_day_buckets(start_iso, end_iso, sort_order, max_day_lookback)

        has_app_filter = bool(app_id and app_id != "All")
        has_search = bool(search)
        filter_expr = Attr("app_id").eq(app_id) if has_app_filter else None

        cursor_state = _decode_cursor(cursor) or {}
        day_idx = int(cursor_state.get("day_idx", 0))
        lek = cursor_state.get("lek")

        collected: List[Dict[str, Any]] = []
        next_cursor_obj: Optional[Dict[str, Any]] = None

        while day_idx < len(days) and len(collected) < limit:
            day_str = days[day_idx]
            remaining = limit - len(collected)
            kce = Key("GSI1PK").eq(f"DAY#{day_str}")

            if start_iso and end_iso:
                kce = kce & Key("GSI1SK").between(f"TS#{start_iso}", f"TS#{end_iso}~")
            elif start_iso:
                kce = kce & Key("GSI1SK").gte(f"TS#{start_iso}")
            elif end_iso:
                kce = kce & Key("GSI1SK").lte(f"TS#{end_iso}~")

            kwargs: Dict[str, Any] = {
                "IndexName": "DayOverviewIndex",
                "KeyConditionExpression": kce,
                "ScanIndexForward": sort_order == "asc",
                "Limit": remaining,
            }
            if filter_expr is not None:
                kwargs["FilterExpression"] = filter_expr
            if lek:
                kwargs["ExclusiveStartKey"] = lek

            res = self.table.query(**kwargs)
            for it in res.get("Items", []):
                if not has_search or _matches_item(it, app_id=None, search=search):
                    collected.append(_format_header(it, include_points=include_points))

            res_lek = res.get("LastEvaluatedKey")
            if res_lek and len(collected) >= limit:
                next_cursor_obj = {"day_idx": day_idx, "lek": res_lek}
                break
            elif res_lek:
                lek = res_lek
            else:
                day_idx += 1
                lek = None
                if len(collected) >= limit and day_idx < len(days):
                    next_cursor_obj = {"day_idx": day_idx, "lek": None}
                    break

        return collected, _encode_cursor(next_cursor_obj)

    def count_overview(
        self,
        device_id: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        max_day_lookback: int = 90,
        app_id: Optional[str] = None,
        search: Optional[str] = None,
    ) -> int:
        """Count all telemetry packets in DynamoDB matching the supplied filters."""
        start_iso = _normalize_iso_utc(start_time)
        end_iso = _normalize_iso_utc(end_time)
        has_app_filter = bool(app_id and app_id != "All")
        has_search = bool(search)
        filter_expr = Attr("app_id").eq(app_id) if has_app_filter else None
        table = self.table

        if device_id and device_id != "All":
            pk = f"DEV#{device_id}"
            if start_iso and end_iso:
                kce = Key("PK").eq(pk) & Key("SK").between(f"TS#{start_iso}", f"TS#{end_iso}~")
            elif start_iso:
                kce = Key("PK").eq(pk) & Key("SK").gte(f"TS#{start_iso}")
            elif end_iso:
                kce = Key("PK").eq(pk) & Key("SK").lte(f"TS#{end_iso}~")
            else:
                kce = Key("PK").eq(pk)

            total = 0
            lek = None
            while True:
                kwargs: Dict[str, Any] = {"KeyConditionExpression": kce}
                if filter_expr is not None:
                    kwargs["FilterExpression"] = filter_expr
                if has_search:
                    kwargs["ProjectionExpression"] = "app_id, device_id"
                else:
                    kwargs["Select"] = "COUNT"
                if lek:
                    kwargs["ExclusiveStartKey"] = lek
                res = table.query(**kwargs)
                if has_search:
                    total += sum(1 for it in res.get("Items", []) if _matches_item(it, None, search))
                else:
                    total += int(res.get("Count", 0))
                lek = res.get("LastEvaluatedKey")
                if not lek:
                    break
            return total

        days = _build_day_buckets(start_iso, end_iso, "desc", max_day_lookback)

        def _count_day(day_str: str) -> int:
            kce = Key("GSI1PK").eq(f"DAY#{day_str}")
            if start_iso and end_iso:
                kce = kce & Key("GSI1SK").between(f"TS#{start_iso}", f"TS#{end_iso}~")
            elif start_iso:
                kce = kce & Key("GSI1SK").gte(f"TS#{start_iso}")
            elif end_iso:
                kce = kce & Key("GSI1SK").lte(f"TS#{end_iso}~")

            day_total = 0
            lek = None
            while True:
                kwargs: Dict[str, Any] = {
                    "IndexName": "DayOverviewIndex",
                    "KeyConditionExpression": kce,
                }
                if filter_expr is not None:
                    kwargs["FilterExpression"] = filter_expr
                if has_search:
                    kwargs["ProjectionExpression"] = "app_id, device_id"
                else:
                    kwargs["Select"] = "COUNT"
                if lek:
                    kwargs["ExclusiveStartKey"] = lek
                res = table.query(**kwargs)
                if has_search:
                    day_total += sum(1 for it in res.get("Items", []) if _matches_item(it, None, search))
                else:
                    day_total += int(res.get("Count", 0))
                lek = res.get("LastEvaluatedKey")
                if not lek:
                    break
            return day_total

        if len(days) <= 1:
            return sum(_count_day(d) for d in days)

        with ThreadPoolExecutor(max_workers=min(8, len(days))) as pool:
            return sum(pool.map(_count_day, days))

    def discover_sources(self, max_day_lookback: int = 90) -> Tuple[List[str], List[str]]:
        """Scan DayOverviewIndex projections to discover existing app_ids and device_ids."""
        days = _build_day_buckets(None, None, "desc", max_day_lookback)
        table = self.table

        def _scan_day(day_str: str) -> Tuple[set, set]:
            apps = set()
            devs = set()
            lek = None
            while True:
                kwargs: Dict[str, Any] = {
                    "IndexName": "DayOverviewIndex",
                    "KeyConditionExpression": Key("GSI1PK").eq(f"DAY#{day_str}"),
                    "ProjectionExpression": "app_id, device_id",
                }
                if lek:
                    kwargs["ExclusiveStartKey"] = lek
                res = table.query(**kwargs)
                for it in res.get("Items", []):
                    aid = it.get("app_id")
                    did = it.get("device_id")
                    if aid and aid != "Unknown":
                        apps.add(str(aid))
                    if did and did != "Unknown":
                        devs.add(str(did))
                lek = res.get("LastEvaluatedKey")
                if not lek:
                    break
            return apps, devs

        all_apps: set = set()
        all_devs: set = set()
        with ThreadPoolExecutor(max_workers=min(8, len(days) or 1)) as pool:
            for apps, devs in pool.map(_scan_day, days):
                all_apps.update(apps)
                all_devs.update(devs)

        return sorted(all_apps), sorted(all_devs)

    def iter_export_items(
        self,
        device_id: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        sort_order: str = "desc",
        app_id: Optional[str] = None,
        include_points: bool = True,
    ):
        """Generator yielding all matching headers (with points_bin) for CSV export."""
        cursor = None
        while True:
            items, cursor = self.query_overview(
                device_id=device_id,
                start_time=start_time,
                end_time=end_time,
                limit=200,
                sort_order=sort_order,
                cursor=cursor,
                include_points=include_points,
                max_day_lookback=90,
                app_id=app_id,
            )
            for item in items:
                yield item
            if not cursor:
                break

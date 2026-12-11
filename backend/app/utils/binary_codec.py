from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple, Union


PACKET_BYTE_LENGTH = 246
POINTS_PER_PACKET = 80
POINTS_BINARY_LENGTH = 240
VALID_TAIL_MARKERS = {0xFE, 0x01}


def parse_utc_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 string or epoch (seconds/milliseconds) into a UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # epoch milliseconds
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if isinstance(value, str):
        raw = value.strip()
        if raw.isdigit():
            return parse_utc_timestamp(int(raw))
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def extract_anchor_timestamp(
    pkt: Dict[str, Any],
    fallback_utc: datetime,
    session_anchor: Optional[Tuple[datetime, str]] = None,
) -> Tuple[datetime, str]:
    """
    Alternative 1 Timestamp Extraction:
    1. Prefer per-packet mobile capture timestamp if present.
    2. Else use session-level anchor (e.g., X-Upload-Time header or presign ble_received_at).
    3. Fall back to cloud 'uploaded_at' only when neither is provided.
    Returns (anchor_utc, source_label).
    """
    data_wrapper = pkt.get("data") if isinstance(pkt.get("data"), dict) else {}
    inner_data = data_wrapper.get("data") if isinstance(data_wrapper.get("data"), dict) else {}

    candidates = [
        ("ble_received_at", pkt.get("ble_received_at")),
        ("bleReceivedAt", pkt.get("bleReceivedAt")),
        ("triggerTimestamp", pkt.get("triggerTimestamp")),
        ("trigger_timestamp", pkt.get("trigger_timestamp")),
        ("app_timestamp", pkt.get("timestamp")),
        ("data_timestamp", data_wrapper.get("timestamp")),
        ("inner_timestamp", inner_data.get("timestamp")),
    ]
    for label, val in candidates:
        parsed = parse_utc_timestamp(val)
        if parsed is not None:
            return parsed, label

    if session_anchor is not None:
        return session_anchor

    return fallback_utc, "cloud_uploaded_at"


def _to_signed_int8(byte_val: int) -> int:
    return byte_val - 256 if byte_val >= 128 else byte_val


def _from_signed_int8(val: int) -> int:
    clamped = max(-128, min(127, int(val)))
    return clamped & 0xFF


def pack_points_binary(points: List[Dict[str, Any]]) -> bytes:
    """Pack up to 80 {x, y, z} points into a contiguous 240-byte signed-8-bit payload."""
    buf = bytearray()
    for pt in points[:POINTS_PER_PACKET]:
        buf.append(_from_signed_int8(pt.get("x", 0)))
        buf.append(_from_signed_int8(pt.get("y", 0)))
        buf.append(_from_signed_int8(pt.get("z", 0)))
    return bytes(buf)


def encode_246_hex(
    device_id: Any,
    packet_id_num: int,
    total_packets: int,
    points_bin: Union[bytes, bytearray, memoryview],
    tail_byte: int = 0xFE,
) -> str:
    """Reconstruct a 246-byte space-separated uppercase hex packet from stored telemetry fields."""
    raw_points = bytes(points_bin)
    if len(raw_points) < POINTS_BINARY_LENGTH:
        raw_points = raw_points + b"\xff" * (POINTS_BINARY_LENGTH - len(raw_points))
    else:
        raw_points = raw_points[:POINTS_BINARY_LENGTH]

    pkt_num = int(packet_id_num or 0) & 0xFFFF
    tot_pkts = int(total_packets or 0) & 0xFFFF
    dev_str = str(device_id or "0")
    dev_byte = (int(dev_str) & 0xFF) if dev_str.isdigit() else 0

    buf = bytearray(PACKET_BYTE_LENGTH)
    buf[0] = pkt_num & 0xFF
    buf[1] = (pkt_num >> 8) & 0xFF
    buf[2] = dev_byte
    buf[3:243] = raw_points
    buf[243] = tot_pkts & 0xFF
    buf[244] = (tot_pkts >> 8) & 0xFF
    buf[245] = tail_byte & 0xFF
    return " ".join(f"{b:02X}" for b in buf)


def unpack_points_binary(points_bin: Union[bytes, bytearray, memoryview]) -> List[Dict[str, int]]:
    """Unpack 240-byte binary buffer into [{point_index, x, y, z}, ...]."""
    raw = bytes(points_bin)
    points: List[Dict[str, int]] = []
    idx = 0
    for offset in range(0, len(raw) - 2, 3):
        points.append({
            "point_index": idx,
            "x": _to_signed_int8(raw[offset]),
            "y": _to_signed_int8(raw[offset + 1]),
            "z": _to_signed_int8(raw[offset + 2]),
        })
        idx += 1
    return points


def tokenize_hex_stream(raw_data: str) -> List[int]:
    """Normalize contiguous or whitespace-separated hex string into byte integers."""
    if not isinstance(raw_data, str) or not raw_data.strip():
        return []
    stripped = raw_data.strip()
    if " " in stripped or "\n" in stripped or "\t" in stripped:
        parts = stripped.split()
        if all(len(p) == 2 for p in parts):
            return [int(p, 16) for p in parts]
    cleaned = "".join(c for c in stripped if c.isalnum())
    if len(cleaned) % 2 != 0:
        raise ValueError(f"Odd hex string length: {len(cleaned)}")
    return [int(cleaned[i : i + 2], 16) for i in range(0, len(cleaned), 2)]


def decode_246_chunk(chunk: List[int], strict_tail: bool = True) -> Dict[str, Any]:
    """
    Decode a single 246-byte DataLogger chunk matching packet_processor.py byte layout:
    - Bytes 0-1:   packet_id_num (uint16 little-endian)
    - Byte 2:      device_id (uint8 decimal string)
    - Bytes 3-242: 80 XYZ signed 8-bit coordinates (240 bytes)
    - Bytes 243-244: total_packets (uint16 little-endian)
    - Byte 245:    tail integrity marker (0xFE)
    """
    if len(chunk) != PACKET_BYTE_LENGTH:
        raise ValueError(f"Expected {PACKET_BYTE_LENGTH} bytes, got {len(chunk)}")

    tail_byte = chunk[245]
    if strict_tail and tail_byte not in VALID_TAIL_MARKERS:
        raise ValueError(f"Invalid tail marker: expected one of {{0xFE, 0x01}}, got 0x{tail_byte:02X}")

    packet_id_num = (chunk[1] << 8) + chunk[0]
    device_id = str(chunk[2])
    points_bin = bytes(chunk[3:243])
    total_packets = (chunk[244] << 8) + chunk[243]
    raw_hex = " ".join(f"{b:02X}" for b in chunk)

    return {
        "device_id": device_id,
        "packet_id_num": packet_id_num,
        "total_packets": total_packets,
        "points_bin": points_bin,
        "points_count": len(points_bin) // 3,
        "raw_hex": raw_hex,
    }


def decode_payload_packets(
    payload: Union[Dict[str, Any], List[Dict[str, Any]]],
    uploaded_at: Optional[datetime] = None,
    strict_tail: bool = True,
    session_upload_time: Optional[str] = None,
    session_time_source: str = "x_upload_time",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Decode an ingested JSON payload (single object or list of packets) into normalized
    telemetry records with Alternative 1 timestamps (recorded_at & uploaded_at).

    When total_packets > 0 and 0 <= packet_id_num <= total_packets, timestamps are
    computed deterministically across multi-chunk uploads using:
        recorded_at = anchor_ts - (total_packets - packet_id_num) * 8s
    so chunks processed out-of-order on stateless Lambdas never collide.

    Returns (decoded_records, errors).
    """
    now_utc = uploaded_at or datetime.now(timezone.utc)
    parsed_session_ts = parse_utc_timestamp(session_upload_time)
    session_anchor = (parsed_session_ts, session_time_source) if parsed_session_ts is not None else None
    packets_list = payload if isinstance(payload, list) else [payload]

    grouped_by_device: Dict[str, List[Dict[str, Any]]] = {}
    errors: List[Dict[str, Any]] = []

    for idx, pkt in enumerate(packets_list):
        if not isinstance(pkt, dict):
            errors.append({"index": idx, "error": "Packet entry is not a JSON object"})
            continue

        data_wrapper = pkt.get("data", pkt)
        inner_data = data_wrapper.get("data", data_wrapper) if isinstance(data_wrapper, dict) else pkt
        if not isinstance(inner_data, dict):
            inner_data = pkt

        app_id = str(inner_data.get("appId") or pkt.get("appId") or "Unknown")
        raw_data = inner_data.get("rawData", "")
        sensor_type = str(inner_data.get("type") or "DataLogger")
        anchor_ts, ts_source = extract_anchor_timestamp(pkt, now_utc, session_anchor=session_anchor)

        json_pkt_id = inner_data.get("packetId")
        json_tot_pkts = inner_data.get("totalPackets")

        if isinstance(raw_data, str) and raw_data.strip():
            try:
                byte_tokens = tokenize_hex_stream(raw_data)
            except ValueError as exc:
                errors.append({"index": idx, "error": str(exc)})
                continue

            if len(byte_tokens) < PACKET_BYTE_LENGTH:
                errors.append({"index": idx, "error": f"Hex stream too short ({len(byte_tokens)} bytes)"})
                continue

            for chunk_start in range(0, len(byte_tokens), PACKET_BYTE_LENGTH):
                chunk = byte_tokens[chunk_start : chunk_start + PACKET_BYTE_LENGTH]
                if len(chunk) != PACKET_BYTE_LENGTH:
                    errors.append({
                        "index": idx,
                        "offset": chunk_start,
                        "error": f"Trailing incomplete chunk ({len(chunk)} bytes)",
                    })
                    continue
                try:
                    decoded = decode_246_chunk(chunk, strict_tail=strict_tail)
                    # Fallback to JSON metadata if binary total_packets was 0
                    if decoded["total_packets"] == 0 and json_tot_pkts:
                        decoded["total_packets"] = int(json_tot_pkts)
                    if decoded["packet_id_num"] == 0 and json_pkt_id:
                        decoded["packet_id_num"] = int(json_pkt_id)
                    decoded.update({
                        "app_id": app_id,
                        "sensor_type": sensor_type,
                        "anchor_ts": anchor_ts,
                        "ts_source": ts_source,
                    })
                    grouped_by_device.setdefault(decoded["device_id"], []).append(decoded)
                except ValueError as exc:
                    errors.append({"index": idx, "offset": chunk_start, "error": str(exc)})
        elif "points" in inner_data and isinstance(inner_data["points"], list):
            dev_id = str(inner_data.get("deviceId") or "Unknown")
            pkt_num = int(json_pkt_id or 0)
            tot_pkts = int(json_tot_pkts or 0)
            points_bin = pack_points_binary(inner_data["points"])
            grouped_by_device.setdefault(dev_id, []).append({
                "app_id": app_id,
                "device_id": dev_id,
                "packet_id_num": pkt_num,
                "total_packets": tot_pkts,
                "points_bin": points_bin,
                "points_count": len(points_bin) // 3,
                "raw_hex": "",
                "sensor_type": sensor_type,
                "anchor_ts": anchor_ts,
                "ts_source": ts_source,
            })
        else:
            errors.append({"index": idx, "error": "Unsupported or empty packet payload"})

    # Assign deterministic timestamps per device
    records: List[Dict[str, Any]] = []
    for dev_id, items in grouped_by_device.items():
        for k, item in enumerate(items):
            tot = int(item.get("total_packets") or 0)
            pkt_num = int(item.get("packet_id_num") or 0)
            if tot > 0 and 0 <= pkt_num <= tot:
                offset_seconds = (tot - pkt_num) * 8
            else:
                offset_seconds = k * 8
            recorded_dt = item["anchor_ts"] - timedelta(seconds=offset_seconds)
            item["recorded_at"] = recorded_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            item["recorded_date"] = recorded_dt.strftime("%Y-%m-%d")
            item["uploaded_at"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            records.append(item)

    return records, errors

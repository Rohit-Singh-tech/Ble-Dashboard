from datetime import datetime, timezone
import pytest
from app.utils.binary_codec import (
    decode_246_chunk,
    decode_payload_packets,
    encode_246_hex,
    pack_points_binary,
    unpack_points_binary,
)


def make_246_hex_packet(device_id: int, packet_idx: int, total_packets: int, tail: int = 0xFE) -> str:
    """Construct a valid 246-byte packet matching packet_processor.py layout."""
    buf = bytearray(246)
    buf[0] = packet_idx & 0xFF
    buf[1] = (packet_idx >> 8) & 0xFF
    buf[2] = device_id & 0xFF

    for pt in range(80):
        base = 3 + pt * 3
        buf[base] = (60) & 0xFF         # +60
        buf[base + 1] = (-12) & 0xFF    # -12 (two's complement)
        buf[base + 2] = (-128) & 0xFF   # -128 min int8

    buf[243] = total_packets & 0xFF
    buf[244] = (total_packets >> 8) & 0xFF
    buf[245] = tail & 0xFF
    return " ".join(f"{b:02X}" for b in buf)


def test_decode_246_chunk_and_240b_roundtrip():
    hex_str = make_246_hex_packet(device_id=42, packet_idx=300, total_packets=915)
    tokens = [int(x, 16) for x in hex_str.split()]
    decoded = decode_246_chunk(tokens, strict_tail=True)

    assert decoded["device_id"] == "42"
    assert decoded["packet_id_num"] == 300
    assert decoded["total_packets"] == 915
    assert len(decoded["points_bin"]) == 240
    assert decoded["points_count"] == 80

    unpacked = unpack_points_binary(decoded["points_bin"])
    assert len(unpacked) == 80
    assert unpacked[0] == {"point_index": 0, "x": 60, "y": -12, "z": -128}
    assert unpacked[79] == {"point_index": 79, "x": 60, "y": -12, "z": -128}

    reconstructed = encode_246_hex(
        decoded["device_id"],
        decoded["packet_id_num"],
        decoded["total_packets"],
        decoded["points_bin"],
    )
    assert reconstructed == hex_str


def test_decode_246_chunk_accepts_hardware_0x01_tail():
    hex_str = make_246_hex_packet(device_id=17, packet_idx=3719, total_packets=7192, tail=0x01)
    tokens = [int(x, 16) for x in hex_str.split()]
    decoded = decode_246_chunk(tokens, strict_tail=True)
    assert decoded["device_id"] == "17"
    assert decoded["packet_id_num"] == 3719
    assert decoded["total_packets"] == 7192


def test_strict_tail_marker_rejects_corrupt_packet():
    hex_str = make_246_hex_packet(device_id=11, packet_idx=1, total_packets=10, tail=0xAA)
    tokens = [int(x, 16) for x in hex_str.split()]
    with pytest.raises(ValueError, match="Invalid tail marker"):
        decode_246_chunk(tokens, strict_tail=True)


def test_pack_points_binary_clamps_signed_int8():
    packed = pack_points_binary([{"x": 200, "y": -200, "z": 0}])
    unpacked = unpack_points_binary(packed)
    assert unpacked == [{"point_index": 0, "x": 127, "y": -128, "z": 0}]


def test_alternative1_uses_ble_received_at_over_delayed_upload_time():
    p0 = make_246_hex_packet(device_id=12, packet_idx=1, total_packets=2)
    p1 = make_246_hex_packet(device_id=12, packet_idx=2, total_packets=2)

    payload = {
        "ble_received_at": "2026-12-10T08:00:00Z",
        "data": {
            "data": {
                "appId": "app-1",
                "type": "DataLogger",
                "rawData": f"{p0} {p1}",
            }
        },
    }
    delayed_upload = datetime(2026, 12, 10, 12, 30, 0, tzinfo=timezone.utc)
    records, errors = decode_payload_packets(payload, uploaded_at=delayed_upload, strict_tail=True)

    assert errors == []
    assert len(records) == 2
    # Packet 2 (totalPackets=2) is newest (08:00:00Z); Packet 1 is 8s earlier (07:59:52Z)
    assert records[0]["recorded_at"] == "2026-12-10T07:59:52Z"
    assert records[1]["recorded_at"] == "2026-12-10T08:00:00Z"
    assert records[0]["uploaded_at"] == "2026-12-10T12:30:00Z"
    assert records[0]["ts_source"] == "ble_received_at"


def test_rohit_x_upload_time_with_offset_and_multichunk_packet_id():
    """Verify +05:30 timezone conversion to UTC and deterministic (totalPackets - packetId)*8s."""
    # Simulate Chunk 1 (packet 500) arriving BEFORE Chunk 0 (packet 1)
    p500 = make_246_hex_packet(device_id=11, packet_idx=500, total_packets=500)
    p1 = make_246_hex_packet(device_id=11, packet_idx=1, total_packets=500)

    chunk1_payload = [{"data": {"type": "DataLogger", "appId": "android", "packetId": 500, "totalPackets": 500, "deviceId": "11", "rawData": p500}}]
    chunk0_payload = [{"data": {"type": "DataLogger", "appId": "android", "packetId": 1, "totalPackets": 500, "deviceId": "11", "rawData": p1}}]

    # 2026-12-10T14:40:07+05:30 == 2026-12-10T09:10:07Z
    upload_hdr = "2026-12-10T14:40:07.123+05:30"
    rec1, err1 = decode_payload_packets(chunk1_payload, session_upload_time=upload_hdr)
    rec0, err0 = decode_payload_packets(chunk0_payload, session_upload_time=upload_hdr)

    assert err1 == [] and err0 == []
    assert rec1[0]["recorded_at"] == "2026-12-10T09:10:07Z"
    assert rec1[0]["ts_source"] == "x_upload_time"
    # Packet 1 is (500 - 1) * 8 = 3992 seconds earlier than 09:10:07Z -> 08:03:35Z
    assert rec0[0]["recorded_at"] == "2026-12-10T08:03:35Z"


def test_legacy_payload_without_app_timestamp_falls_back_to_upload_time():
    p0 = make_246_hex_packet(device_id=7, packet_idx=1, total_packets=1)
    payload = {"data": {"appId": "legacy-app", "rawData": p0}}
    upload_dt = datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc)

    records, errors = decode_payload_packets(payload, uploaded_at=upload_dt)
    assert errors == []
    assert records[0]["recorded_at"] == "2026-12-10T10:00:00Z"
    assert records[0]["ts_source"] == "cloud_uploaded_at"

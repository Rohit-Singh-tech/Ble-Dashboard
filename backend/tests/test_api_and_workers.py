import json
from fastapi.testclient import TestClient
from app.main import app
from app.repositories.app_repo import AppRepository
from app.workers.export_worker import handler as export_handler
from app.workers.ingest_worker import handler as ingest_handler
from tests.test_binary_codec import make_246_hex_packet


def _create_admin_and_token(client: TestClient):
    repo = AppRepository()
    repo.ensure_default_admin()
    res = client.post(
        "/api/auth/login",
        json={"identifier": "admin@example.com", "password": "AdminChangeMe123!"},
    )
    assert res.status_code == 200
    return res.json()["access_token"]


def test_ingestion_requires_api_key_or_jwt(aws_fakes):
    client = TestClient(app)
    res = client.post("/api/packets", json={"data": {"rawData": "00"}})
    assert res.status_code == 401


def test_end_to_end_direct_ingest_query_inspect_and_async_csv_export(aws_fakes):
    client = TestClient(app)
    jwt_token = _create_admin_and_token(client)
    jwt_headers = {"Authorization": f"Bearer {jwt_token}"}

    # 1. Mobile app posts burst with Alternative 1 ble_received_at using X-API-Key
    p0 = make_246_hex_packet(device_id=15, packet_idx=1, total_packets=2)
    p1 = make_246_hex_packet(device_id=15, packet_idx=2, total_packets=2)
    ingest_res = client.post(
        "/api/packets",
        headers={"X-API-Key": "test-device-api-key"},
        json={
            "ble_received_at": "2026-12-10T06:00:00Z",
            "data": {
                "data": {
                    "appId": "ble-android-v2",
                    "type": "DataLogger",
                    "rawData": f"{p0} {p1}",
                }
            },
        },
    )
    assert ingest_res.status_code == 202
    job_id = ingest_res.json()["job_id"]
    assert len(aws_fakes["sqs"].messages) == 1

    # 2. Simulate SQS triggering IngestWorker Lambda
    sqs_msg = aws_fakes["sqs"].messages[0]["MessageBody"]
    worker_out = ingest_handler({"Records": [{"messageId": "m1", "body": sqs_msg}]})
    assert worker_out == {"batchItemFailures": []}

    # 3. Verify job status updated to processed and converted X,Y,Z CSV saved to S3
    job_res = client.get(f"/api/jobs/INGEST/{job_id}", headers=jwt_headers)
    assert job_res.status_code == 200
    assert job_res.json()["status"] == "processed"
    assert job_res.json()["packet_count"] == 2
    conv_keys = job_res.json()["metadata"]["converted_s3_keys"]
    assert len(conv_keys) == 1
    assert conv_keys[0].startswith("converted/2026/12/10/device_15/")
    conv_csv = aws_fakes["s3"].objects[("blesense-data-test", conv_keys[0])]["Body"].decode("utf-8")
    assert len(conv_csv.strip().splitlines()) == 161

    # 4. Verify device registration & overview query (DayOverviewIndex + DEV#15)
    dev_res = client.get("/api/packets/devices", headers=jwt_headers)
    assert dev_res.status_code == 200
    assert "15" in dev_res.json()

    list_res = client.get(
        "/api/packets",
        params={"deviceId": "15", "startTime": "2026-12-10T00:00:00Z", "endTime": "2026-12-10T23:59:59Z"},
        headers=jwt_headers,
    )
    assert list_res.status_code == 200
    records = list_res.json()["records"]
    assert len(records) == 2
    assert records[0]["recorded_at"] == "2026-12-10T06:00:00Z"  # packet 2 (newest)
    assert records[1]["recorded_at"] == "2026-12-10T05:59:52Z"  # packet 1 (8s earlier)

    # 5. Inspect single packet (unpacks 240B binary -> 80 XYZ points)
    sk = records[0]["sk"]
    detail_res = client.get(
        "/api/packets/datalogger/detail",
        params={"deviceId": "15", "sk": sk},
        headers=jwt_headers,
    )
    assert detail_res.status_code == 200
    assert len(detail_res.json()["points"]) == 80
    assert detail_res.json()["points"][0] == {"point_index": 0, "x": 60, "y": -12, "z": -128}

    # 6. Trigger async CSV export -> run ExportWorker -> verify Presigned URL
    exp_res = client.post(
        "/api/packets/datalogger/export",
        json={"device_id": "15", "start_time": "2026-12-10T00:00:00Z", "end_time": "2026-12-10T23:59:59Z", "mode": "points"},
        headers=jwt_headers,
    )
    assert exp_res.status_code == 202
    exp_job_id = exp_res.json()["job_id"]
    exp_sqs_body = aws_fakes["sqs"].messages[-1]["MessageBody"]

    exp_worker_out = export_handler({"Records": [{"messageId": "m2", "body": exp_sqs_body}]})
    assert exp_worker_out == {"batchItemFailures": []}

    exp_status = client.get(f"/api/jobs/EXPORT/{exp_job_id}", headers=jwt_headers).json()
    assert exp_status["status"] == "completed"
    assert exp_status["download_url"].startswith("https://s3.test/blesense-data-test/exports/")

    csv_bytes = aws_fakes["s3"].objects[("blesense-data-test", exp_status["s3_key"])]["Body"].decode("utf-8")
    lines = csv_bytes.strip().splitlines()
    # 1 CSV header + (2 packets * 80 points) = 161 lines
    assert len(lines) == 161


def test_presigned_s3_upload_event_triggers_ingest_worker(aws_fakes):
    client = TestClient(app)
    jwt_token = _create_admin_and_token(client)

    # 1. Request presigned S3 upload URL with ble_received_at metadata
    presign_res = client.post(
        "/api/uploads/presign",
        headers={"X-API-Key": "test-device-api-key"},
        json={"device_id": "22", "ble_received_at": "2026-12-10T09:00:00Z"},
    )
    assert presign_res.status_code == 200
    data = presign_res.json()
    s3_key = data["s3_key"]
    job_id = data["job_id"]

    # 2. Simulate mobile app uploading burst directly to S3
    p0 = make_246_hex_packet(device_id=22, packet_idx=10, total_packets=10)
    aws_fakes["s3"].put_object(
        Bucket="blesense-data-test",
        Key=s3_key,
        Body=json.dumps({"data": {"appId": "app-presign", "rawData": p0}}).encode("utf-8"),
    )

    # 3. Simulate S3 ObjectCreated -> SQS event reaching IngestWorker
    s3_event_body = json.dumps({
        "Records": [{"s3": {"bucket": {"name": "blesense-data-test"}, "object": {"key": s3_key}}}]
    })
    out = ingest_handler({"Records": [{"messageId": "m-s3", "body": s3_event_body}]})
    assert out == {"batchItemFailures": []}

    # 4. Verify packet saved with presigned ble_received_at
    res = client.get(
        "/api/packets",
        params={"deviceId": "22"},
        headers={"Authorization": f"Bearer {jwt_token}"},
    )
    assert res.status_code == 200
    assert res.json()["records"][0]["recorded_at"] == "2026-12-10T09:00:00Z"

    job = client.get(f"/api/jobs/INGEST/{job_id}", headers={"Authorization": f"Bearer {jwt_token}"}).json()
    assert job["status"] == "processed"


def test_tag_registry_crud(aws_fakes):
    client = TestClient(app)
    token = _create_admin_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/registry",
        json={"device_id": "15", "name": "Cow-Alpha", "breed": "Sahiwal", "location": "Barn-A"},
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Cow-Alpha"

    list_res = client.get("/api/registry", headers=headers)
    assert len(list_res.json()) == 1

    del_res = client.delete("/api/registry/15", headers=headers)
    assert del_res.status_code == 200
    assert client.get("/api/registry", headers=headers).json() == []


def test_rohit_x_upload_time_header_end_to_end(aws_fakes):
    client = TestClient(app)
    token = _create_admin_and_token(client)
    jwt_headers = {"Authorization": f"Bearer {token}"}

    p1 = make_246_hex_packet(device_id=11, packet_idx=1, total_packets=500)
    p500 = make_246_hex_packet(device_id=11, packet_idx=500, total_packets=500)

    # Send Chunk 1 (packet 500) and Chunk 0 (packet 1) with X-Upload-Time header (+05:30)
    for pkt_id, raw in [(500, p500), (1, p1)]:
        r = client.post(
            "/api/packets",
            headers={
                "X-API-Key": "test-device-api-key",
                "X-Upload-Time": "2026-12-10T14:40:07.123+05:30",
            },
            json=[{
                "data": {
                    "type": "DataLogger",
                    "appId": "rohit-android",
                    "packetId": pkt_id,
                    "totalPackets": 500,
                    "deviceId": "11",
                    "rawData": raw,
                }
            }],
        )
        assert r.status_code == 202

    sqs_records = [
        {"messageId": f"msg-{i}", "body": m["MessageBody"]}
        for i, m in enumerate(aws_fakes["sqs"].messages)
    ]
    assert ingest_handler({"Records": sqs_records}) == {"batchItemFailures": []}

    res = client.get("/api/packets", params={"deviceId": "11"}, headers=jwt_headers)
    assert res.status_code == 200
    recs = res.json()["records"]
    assert len(recs) == 2
    assert recs[0]["recorded_at"] == "2026-12-10T09:10:07Z"
    assert recs[1]["recorded_at"] == "2026-12-10T08:03:35Z"
    assert recs[0]["ts_source"] == "x_upload_time"


def test_apps_listing_app_filter_and_total_counts(aws_fakes):
    client = TestClient(app)
    token = _create_admin_and_token(client)
    jwt_headers = {"Authorization": f"Bearer {token}"}

    p1 = make_246_hex_packet(device_id=17, packet_idx=1, total_packets=2)
    p2 = make_246_hex_packet(device_id=17, packet_idx=2, total_packets=2)
    p3 = make_246_hex_packet(device_id=18, packet_idx=1, total_packets=1)

    for app_id, ts, raw in [
        ("app-alpha", "2026-12-10T06:00:00Z", f"{p1} {p2}"),
        ("app-beta", "2026-12-10T07:00:00Z", p3),
    ]:
        r = client.post(
            "/api/packets",
            headers={"X-API-Key": "test-device-api-key"},
            json={"ble_received_at": ts, "data": {"appId": app_id, "rawData": raw}},
        )
        assert r.status_code == 202

    sqs_records = [
        {"messageId": f"m-{i}", "body": m["MessageBody"]}
        for i, m in enumerate(aws_fakes["sqs"].messages)
    ]
    assert ingest_handler({"Records": sqs_records}) == {"batchItemFailures": []}

    apps_res = client.get("/api/packets/apps", headers=jwt_headers)
    assert apps_res.status_code == 200
    assert apps_res.json() == ["app-alpha", "app-beta"]

    # Total count should reflect all matching packets even when limit=1
    all_res = client.get(
        "/api/packets",
        params={"limit": 1, "startTime": "2026-12-10T00:00:00.000Z", "endTime": "2026-12-10T07:00:00.000Z"},
        headers=jwt_headers,
    )
    assert all_res.status_code == 200
    assert all_res.json()["count"] == 1
    assert all_res.json()["total_count"] == 3

    filtered_res = client.get(
        "/api/packets",
        params={"appId": "app-alpha", "limit": 1, "startTime": "2026-12-10T00:00:00.000Z", "endTime": "2026-12-10T23:59:59.000Z"},
        headers=jwt_headers,
    )
    assert filtered_res.status_code == 200
    assert filtered_res.json()["count"] == 1
    assert filtered_res.json()["total_count"] == 2
    assert filtered_res.json()["records"][0]["app_id"] == "app-alpha"

    proc_res = client.get(
        "/api/packets/datalogger/processed",
        params={"limit": 1, "startTime": "2026-12-10T00:00:00.000Z", "endTime": "2026-12-10T07:00:00.000Z"},
        headers=jwt_headers,
    )
    assert proc_res.status_code == 200
    assert proc_res.json()["count"] == 1
    assert proc_res.json()["total_count"] == 3

    # Export filtered by app_id should only include matching packets
    exp_res = client.post(
        "/api/packets/datalogger/export",
        json={
            "device_id": "All",
            "app_id": "app-alpha",
            "start_time": "2026-12-10T00:00:00.000Z",
            "end_time": "2026-12-10T23:59:59.000Z",
            "mode": "headers",
        },
        headers=jwt_headers,
    )
    assert exp_res.status_code == 202
    exp_job_id = exp_res.json()["job_id"]
    exp_sqs_body = aws_fakes["sqs"].messages[-1]["MessageBody"]
    assert export_handler({"Records": [{"messageId": "m-app", "body": exp_sqs_body}]}) == {"batchItemFailures": []}
    exp_job = client.get(f"/api/jobs/EXPORT/{exp_job_id}", headers=jwt_headers).json()
    csv_text = aws_fakes["s3"].objects[("blesense-data-test", exp_job["s3_key"])]["Body"].decode("utf-8")
    csv_lines = csv_text.strip().splitlines()
    assert len(csv_lines) == 3  # 1 header + 2 app-alpha packets
    assert csv_lines[0] == "Device_ID,Packet_Sequence_Num,Total_Packets,Recorded_At_UTC,Uploaded_At_UTC,Points_Count,Raw_Data"
    assert "App_ID" not in csv_lines[0]
    assert "Timestamp_Source" not in csv_lines[0]
    assert "S3_Raw_Key" not in csv_lines[0]
    assert all(line.startswith("17,") for line in csv_lines[1:])
    assert csv_lines[1].endswith(f",{p2}")
    assert csv_lines[2].endswith(f",{p1}")

    # Verify fallback to binary reconstruction when S3 raw object is unavailable
    aws_fakes["s3"].objects.clear()
    exp_res_fb = client.post(
        "/api/packets/datalogger/export",
        json={
            "device_id": "18",
            "mode": "headers",
        },
        headers=jwt_headers,
    )
    assert exp_res_fb.status_code == 202
    fb_job_id = exp_res_fb.json()["job_id"]
    fb_sqs_body = aws_fakes["sqs"].messages[-1]["MessageBody"]
    assert export_handler({"Records": [{"messageId": "m-fb", "body": fb_sqs_body}]}) == {"batchItemFailures": []}
    fb_job = client.get(f"/api/jobs/EXPORT/{fb_job_id}", headers=jwt_headers).json()
    fb_csv = aws_fakes["s3"].objects[("blesense-data-test", fb_job["s3_key"])]["Body"].decode("utf-8")
    fb_lines = fb_csv.strip().splitlines()
    assert len(fb_lines) == 2
    assert fb_lines[1].endswith(f",{p3}")


def test_normal_user_signup_google_login_and_admin_permissions(aws_fakes, monkeypatch):
    from app.routers import auth as auth_router
    from app.config import settings

    client = TestClient(app)

    # 1. Email + Password Sign Up auto-activates as a normal user (is_superuser=False)
    reg_res = client.post(
        "/api/auth/register",
        json={"email": "operator@example.com", "password": "Password123!"},
    )
    assert reg_res.status_code == 201
    reg_user = reg_res.json()
    assert reg_user["email"] == "operator@example.com"
    assert reg_user["is_active"] is True
    assert reg_user["is_verified"] is True
    assert reg_user["is_superuser"] is False

    # Normal user can log in immediately without email verification
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "operator@example.com", "password": "Password123!"},
    )
    assert login_res.status_code == 200
    normal_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # Normal user can view dashboard data, profile, and read registry, but gets 403 on admin endpoints
    assert client.get("/api/users/me", headers=normal_headers).status_code == 200
    assert client.get("/api/packets", headers=normal_headers).status_code == 200
    assert client.get("/api/registry", headers=normal_headers).status_code == 200
    assert client.get("/api/users/", headers=normal_headers).status_code == 403
    assert client.post(
        "/api/registry",
        json={"device_id": "99", "name": "Blocked"},
        headers=normal_headers,
    ).status_code == 403

    # 2. Public auth config exposes google_enabled / google_client_id
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client.apps.googleusercontent.com")
    cfg_res = client.get("/api/auth/config")
    assert cfg_res.status_code == 200
    assert cfg_res.json() == {
        "google_enabled": True,
        "google_client_id": "test-google-client.apps.googleusercontent.com",
    }

    # 3. Google / Gmail login creates normal user on first login and logs in seamlessly
    monkeypatch.setattr(
        auth_router,
        "_verify_google_token",
        lambda credential=None, access_token=None: {
            "email": "gmail.user@gmail.com",
            "name": "Gmail User",
        },
    )
    g_res = client.post("/api/auth/google", json={"access_token": "fake-google-token"})
    assert g_res.status_code == 200
    g_body = g_res.json()
    assert g_body["user"]["email"] == "gmail.user@gmail.com"
    assert g_body["user"]["is_superuser"] is False
    assert g_body["user"]["is_active"] is True
    assert g_body["user"]["is_verified"] is True

    gmail_headers = {"Authorization": f"Bearer {g_body['access_token']}"}
    assert client.get("/api/users/me", headers=gmail_headers).status_code == 200
    assert client.get("/api/users/", headers=gmail_headers).status_code == 403


def test_forgot_password_otp_recovery_flow(aws_fakes, monkeypatch):
    from app.routers import auth as auth_router

    client = TestClient(app)

    reg_res = client.post(
        "/api/auth/register",
        json={"email": "otpuser@example.com", "password": "OldPassword123!"},
    )
    assert reg_res.status_code == 201

    sent_otps = []
    monkeypatch.setattr(
        auth_router,
        "send_password_reset_otp_email",
        lambda to_email, username, otp: sent_otps.append((to_email, username, otp)) or True,
    )

    forgot_res = client.post("/api/auth/forgot-password", json={"email": "otpuser@example.com"})
    assert forgot_res.status_code == 200
    assert len(sent_otps) == 1
    otp_code = sent_otps[0][2]
    assert len(otp_code) == 6
    assert otp_code.isdigit()

    wrong_otp = "000000" if otp_code != "000000" else "999999"
    bad_verify = client.post(
        "/api/auth/verify-reset-otp",
        json={"email": "otpuser@example.com", "otp": wrong_otp},
    )
    assert bad_verify.status_code == 400

    ok_verify = client.post(
        "/api/auth/verify-reset-otp",
        json={"email": "otpuser@example.com", "otp": otp_code},
    )
    assert ok_verify.status_code == 200
    verify_body = ok_verify.json()
    assert verify_body["verified"] is True
    reset_token = verify_body["reset_token"]
    assert reset_token

    reset_res = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "NewPassword456!"},
    )
    assert reset_res.status_code == 200

    # Reset token cannot be reused
    reuse_res = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "AnotherPass789!"},
    )
    assert reuse_res.status_code == 400

    # Old password fails, new password succeeds
    old_login = client.post(
        "/api/auth/login",
        json={"identifier": "otpuser@example.com", "password": "OldPassword123!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"identifier": "otpuser@example.com", "password": "NewPassword456!"},
    )
    assert new_login.status_code == 200
    assert new_login.json()["access_token"]


def test_signup_requires_otp_verification_before_creating_user(aws_fakes, monkeypatch):
    from app.routers import auth as auth_router
    from app.repositories.app_repo import AppRepository

    client = TestClient(app)
    repo = AppRepository(aws_fakes["app_table"])

    sent_otps = []
    monkeypatch.setattr(
        auth_router,
        "send_signup_otp_email",
        lambda to_email, username, otp: sent_otps.append((to_email, username, otp)) or True,
    )

    send_res = client.post(
        "/api/auth/register/send-otp",
        json={"username": "New Operator", "email": "newsignup@example.com", "password": "SignupPass123!"},
    )
    assert send_res.status_code == 200
    assert len(sent_otps) == 1
    otp_code = sent_otps[0][2]
    assert len(otp_code) == 6
    assert otp_code.isdigit()

    # User must NOT exist before OTP verification
    assert repo.get_user_by_email("newsignup@example.com") is None
    pre_login = client.post(
        "/api/auth/login",
        json={"identifier": "newsignup@example.com", "password": "SignupPass123!"},
    )
    assert pre_login.status_code == 401

    # Wrong OTP fails and still does not create the user
    wrong_otp = "111111" if otp_code != "111111" else "222222"
    bad_verify = client.post(
        "/api/auth/register/verify-otp",
        json={"email": "newsignup@example.com", "otp": wrong_otp},
    )
    assert bad_verify.status_code == 400
    assert repo.get_user_by_email("newsignup@example.com") is None

    # Correct OTP verifies and creates the normal user + returns JWT
    ok_verify = client.post(
        "/api/auth/register/verify-otp",
        json={"email": "newsignup@example.com", "otp": otp_code},
    )
    assert ok_verify.status_code == 201
    verify_body = ok_verify.json()
    assert verify_body["user"]["email"] == "newsignup@example.com"
    assert verify_body["user"]["is_active"] is True
    assert verify_body["user"]["is_verified"] is True
    assert verify_body["user"]["is_superuser"] is False

    created_user = repo.get_user_by_email("newsignup@example.com")
    assert created_user is not None
    assert repo.get_pending_signup("newsignup@example.com") is None

    user_headers = {"Authorization": f"Bearer {verify_body['access_token']}"}
    assert client.get("/api/users/me", headers=user_headers).status_code == 200
    assert client.get("/api/users/", headers=user_headers).status_code == 403

    # Subsequent password login succeeds
    post_login = client.post(
        "/api/auth/login",
        json={"identifier": "newsignup@example.com", "password": "SignupPass123!"},
    )
    assert post_login.status_code == 200
    assert post_login.json()["access_token"]


def test_otp_email_delivery_failure_returns_502_and_cleans_up(aws_fakes, monkeypatch):
    from app.routers import auth as auth_router
    from app.repositories.app_repo import AppRepository

    client = TestClient(app)
    repo = AppRepository(aws_fakes["app_table"])

    monkeypatch.setattr(auth_router, "send_signup_otp_email", lambda *args, **kwargs: False)
    fail_signup = client.post(
        "/api/auth/register/send-otp",
        json={"username": "Blocked User", "email": "blocked@example.com", "password": "Password123!"},
    )
    assert fail_signup.status_code == 502
    assert repo.get_pending_signup("blocked@example.com") is None

    # Register existing user directly, then simulate SES failure during forgot-password
    reg_res = client.post(
        "/api/auth/register",
        json={"email": "resetfail@example.com", "password": "Password123!"},
    )
    assert reg_res.status_code == 201
    monkeypatch.setattr(auth_router, "send_password_reset_otp_email", lambda *args, **kwargs: False)
    fail_forgot = client.post("/api/auth/forgot-password", json={"email": "resetfail@example.com"})
    assert fail_forgot.status_code == 502
    updated = repo.get_user_by_email("resetfail@example.com")
    assert updated.get("reset_otp_hash") is None


def test_smtp_email_sender_uses_app_password_and_starttls(monkeypatch):
    from app.config import settings
    from app.services import email_service

    sent_calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            sent_calls.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            sent_calls.append(("ehlo",))

        def starttls(self):
            sent_calls.append(("starttls",))

        def login(self, user, password):
            sent_calls.append(("login", user, password))

        def send_message(self, msg):
            sent_calls.append(("send_message", msg["From"], msg["To"], msg["Subject"], bool(msg["Message-ID"]), bool(msg["Date"])))

    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "ENVIRONMENT", "dev")
    monkeypatch.setattr(settings, "SES_FROM_EMAIL", "awadhropar@gmail.com")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")

    ok = email_service.send_signup_otp_email("newuser@gmail.com", "NewUser", "123456")
    assert ok is True
    assert ("init", "smtp.gmail.com", 587) in sent_calls
    assert ("starttls",) in sent_calls
    assert ("login", "awadhropar@gmail.com", "abcdefghijklmnop") in sent_calls
    assert (
        "send_message",
        "awadhropar@gmail.com",
        "newuser@gmail.com",
        "Your BLE Sense verification code",
        True,
        True,
    ) in sent_calls


def test_list_apps_excludes_stale_apps_without_telemetry_data(aws_fakes):
    from datetime import datetime, timezone
    from app.repositories.app_repo import AppRepository

    client = TestClient(app)
    token = _create_admin_and_token(client)
    jwt_headers = {"Authorization": f"Bearer {token}"}
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    p_active = make_246_hex_packet(device_id=17, packet_idx=1, total_packets=1)
    p_deleted = make_246_hex_packet(device_id=18, packet_idx=1, total_packets=1)

    for aid, raw in [("app-active", p_active), ("app-deleted", p_deleted)]:
        r = client.post(
            "/api/packets",
            headers={"X-API-Key": "test-device-api-key"},
            json={"ble_received_at": now_iso, "data": {"appId": aid, "rawData": raw}},
        )
        assert r.status_code == 202

    sqs_records = [
        {"messageId": f"m-stale-{i}", "body": m["MessageBody"]}
        for i, m in enumerate(aws_fakes["sqs"].messages)
    ]
    assert ingest_handler({"Records": sqs_records}) == {"batchItemFailures": []}

    assert client.get("/api/packets/apps", headers=jwt_headers).json() == ["app-active", "app-deleted"]

    # Simulate telemetry rows for app-deleted being removed/expired from BleSense_Telemetry
    telemetry_table = aws_fakes["telemetry_table"]
    stale_keys = [k for k, v in telemetry_table.items.items() if v.get("app_id") == "app-deleted"]
    assert stale_keys
    for k in stale_keys:
        del telemetry_table.items[k]

    # /api/packets/apps must not show app_ids whose telemetry data is absent from DB
    apps_after = client.get("/api/packets/apps", headers=jwt_headers)
    assert apps_after.status_code == 200
    assert apps_after.json() == ["app-active"]
    assert AppRepository(aws_fakes["app_table"]).list_app_ids() == ["app-active"]

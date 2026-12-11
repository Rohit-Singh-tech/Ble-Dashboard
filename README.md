# BLE Sense Ecosystem — AWS SAM Serverless Backend

Serverless AWS implementation of the **BLE Sense** telemetry platform using **AWS SAM, API Gateway (HTTP API), AWS Lambda (FastAPI + Mangum), Amazon S3, Amazon SQS (+ DLQ), and Amazon DynamoDB**.

Designed specifically for **Offline-Store -> App-Trigger -> Burst-Dump** workloads:
- **Zero Timeouts:** Direct-to-S3 Presigned PUT uploads (`POST /api/uploads/presign`) & fast `202 Accepted` ingestion (`POST /api/packets`) + async S3 CSV exports (`POST /api/packets/datalogger/export`).
- **90%+ Storage Reduction:** 80 XYZ signed 8-bit coordinates per 246-byte packet are packed into a single **240-byte Binary (`B`)** attribute inside one `<1 KB` DynamoDB item, with 90-day TTL auto-expiry and compressed S3 raw archival (Glacier IR after 30 days).
- **Alternative 1 Timestamp Strategy:** Keeps the 246-byte BLE binary array untouched. Mobile app captures `ble_received_at` in JSON on BLE dump completion; backend stores dual timestamps (`recorded_at` and `uploaded_at`) with immutable DynamoDB Sort Keys.

---

## Project Structure

```text
Ble_Sense_Backend_AWS/
├── template.yaml                  # AWS SAM Infrastructure template
├── samconfig.toml                 # SAM deployment parameters
├── BLE_Sense_AWS_Architecture_Design.{md,docx,pdf}
└── backend/
    ├── requirements.txt
    ├── app/
    │   ├── main.py                # FastAPI app + Mangum Lambda handler
    │   ├── config.py              # Environment-driven configuration
    │   ├── security.py            # bcrypt, JWT, X-API-Key verification
    │   ├── db/aws_clients.py      # Shared boto3 clients (DynamoDB, S3, SQS, SES)
    │   ├── utils/binary_codec.py  # 246B hex decode (0xFE check), 240B pack/unpack, Alt-1 timestamps
    │   ├── repositories/          # BleSense_Telemetry & BleSense_App DynamoDB layers
    │   ├── services/              # Amazon SES email service
    │   ├── schemas/               # Pydantic models
    │   ├── routers/               # auth, users, uploads, packets, datalogger, registry
    │   └── workers/               # SQS ingest_worker & export_worker Lambdas
    └── tests/                     # pytest automated test suite
```

---

## Local Testing (`pytest`)

```powershell
cd backend
pytest -v
```

---

## Deploying to AWS with AWS SAM

### Prerequisites
1. Install [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) and configure `aws configure`.
2. Verify your sender email in **Amazon SES** (for registration verification and password reset emails).

### Build & Deploy
```powershell
sam build --use-container
sam deploy --guided
```
During `--guided` (or via `--parameter-overrides`), provide strong values for `JwtSecretKey`, `IngestionApiKey`, `SesFromEmail`, `FrontendUrl`, and `DefaultAdminPassword`.

---

## Key API Endpoints

| Endpoint | Auth | Purpose |
| :--- | :--- | :--- |
| `POST /api/uploads/presign` | `X-API-Key` / JWT | Issues S3 Presigned PUT URL for massive bursts (>10 MB); S3 event auto-triggers SQS |
| `POST /api/packets` | `X-API-Key` / JWT | Compresses payload to S3, queues SQS job, returns `202 Accepted` |
| `GET /api/packets` | JWT | Cursor-paginated telemetry overview (`DayOverviewIndex` or `DEV#{id}`) |
| `GET /api/packets/datalogger/detail?deviceId=...&sk=...` | JWT | Single packet detail with unpacked 80 XYZ coordinates |
| `POST /api/packets/datalogger/export` | JWT | Queues async CSV export to S3 (`GET /api/jobs/EXPORT/{job_id}` for download URL) |
| `GET /api/registry` / `POST /api/registry` | JWT / Admin | Cattle/Tag Registry management |

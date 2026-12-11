# BLE Sense Ecosystem — AWS Cloud Architecture & Migration Design

**Document Version:** 1.0  
**Date:** December 8, 2026  
**Source Repository:** [Rohit-Singh-tech/Ble-Sense](https://github.com/Rohit-Singh-tech/Ble-Sense)  
**Target Stack:** Amazon S3 + Amazon SQS + Amazon DynamoDB + AWS Lambda / API Gateway + CloudFront  

---

## 1. Executive Summary

The **BLE Sense Ecosystem** is an end-to-end IoT telemetry platform designed to collect, decode, store, and visualize high-frequency Bluetooth Low Energy (BLE) sensor data (including 3-axis XYZ DataLogger packets and environmental readings) alongside device/tag registry metadata (`TagRegistry`).

### 1.1 Real-World Workload Profile
Unlike 24/7 continuous-streaming IoT systems, BLE Sense operates on an **Offline-Store -> App-Trigger -> Burst-Dump** model:
1. BLE sensor tags collect and store readings locally in flash memory over hours or days.
2. When a field operator opens the **BleSense Mobile App** and sends a trigger command, the BLE tags transmit all accumulated **246-byte binary packets** in a sudden, high-volume burst.
3. The mobile app uploads the concatenated payload (often hundreds or thousands of packets—up to 800,000+ XYZ points) to the backend API in one or a few large requests.
4. Between field triggers, the ingestion pipeline remains largely idle while dashboard users inspect telemetry, manage tag registries, and export historical CSV datasets.

### 1.2 Why the Current Render + Local PC Architecture Hits Limits
Analysis of the existing codebase (`Rohit-Singh-tech/Ble-Sense`) reveals five root causes behind Render timeouts, OOM crashes, and database storage limits:

| Bottleneck | Root Cause in Current Codebase | Impact |
| :--- | :--- | :--- |
| **Database Storage Explosion** | Each 246-byte packet creates 1 `raw_packets` JSON row, 1 `datalogger_headers` row, 1 `sensor_packets` row, and **80 separate `datalogger_points` rows**. | ~6–10 KB of PostgreSQL storage per 246-byte packet (**30x–40x storage bloat**), rapidly exhausting starter DB quotas. |
| **HTTP Request Timeouts** | `POST /api/packets` decodes and bulk-inserts synchronously; `GET /api/packets/datalogger/export/csv` streams entire result sets over a single HTTP response. | Large burst uploads and full-history CSV downloads exceed cloud proxy/Render HTTP timeouts. |
| **Memory Spikes (OOM)** | Decoding 10,000 packets (800,000 XYZ coordinates) inside a 512 MB RAM web container (`packet_processor.py` explicitly calls `gc.collect()`). | Container crashes and restarts mid-upload. |
| **Volatile In-Memory Queue** | `POST /api/packets/datalogger` uses `asyncio.Queue` in process RAM (`queue.py`). | Server restarts or Render sleeps orphan `pending` packets in the database until manually reprocessed. |
| **Fragile Local Failover** | `auto_register_tunnel.py` and `tunnel_manager.py` rely on a Windows PC running `cloudflared` 24/7 with one-way manual DB cloning (`sync_render_to_local.py`). | Single point of failure, Windows-only scripts, ephemeral tunnel URLs, and split-brain data risk. |

---

## 2. Target AWS Serverless Architecture

To eliminate server timeouts, cold-start failures, and database storage caps while keeping idle costs near zero, the recommended architecture uses **Amazon S3 + Amazon SQS + Amazon DynamoDB + AWS Lambda + HTTP API Gateway**.

```text
+-----------------------------------------------------------------------------+
|                           CLIENTS & EDGE LAYER                              |
|                                                                             |
|  [BleSense Mobile App]                        [Web Dashboard Users]         |
|   (Trigger + Burst Dump)                       (React 19 + Vite SPA)        |
+------------+----------------------------------------+-----------------------+
             |                                        |
             | 1. Request Presigned URL               | HTTPS (Custom Domain)
             |    or POST /api/packets                v
             v                                 [Amazon CloudFront + ACM]
   [Amazon API Gateway (HTTP API)]                    |
             |                                        v
             v                                 [Amazon S3 (Static Web)]
   [FastAPI on AWS Lambda (Mangum)]
     |            |               |
     | (A) Auth,  | (B) Presigned | (C) Fallback Direct POST:
     | Registry,  |     PUT URL   |     Dump raw body -> S3,
     | Queries    |               |     Return 202 in <100 ms
     |            v               v
     |      +---------------------------------------+
     |      |           Amazon S3 Bucket            |
     |      |  - raw/{YYYY}/{MM}/{DD}/...json.gz    |
     |      |  - archive/...parquet (Cold Tier)     |
     |      |  - exports/{job_id}/data.csv          |
     |      +-------------------+-------------------+
     |                          |
     |                          | S3 ObjectCreated Event
     |                          v
     |      +---------------------------------------+
     |      |       Amazon SQS (+ DLQ)              |
     |      |  - ble-ingest-queue                   |
     |      |  - ble-export-queue                   |
     |      +-------------------+-------------------+
     |                          |
     |                          | Batched / Chunked Trigger
     |                          v
     |      +---------------------------------------+
     |      |    AWS Lambda Worker Functions        |
     |      |  - Hex Decoder (246B -> 240B binary)  |
     |      |  - Chunked BatchWriteItem (25/batch)  |
     |      |  - Async CSV Builder -> S3            |
     |      +-------------------+-------------------+
     |                          |
     v                          v
+-----------------------------------------------------------------------------+
|                        Amazon DynamoDB (On-Demand)                          |
|  1. BleSense_Telemetry  (1 item/packet, 240B binary points, TTL auto-tier)  |
|  2. BleSense_App        (Users, TagRegistry, Queue/Export Job Tracking)     |
+-----------------------------------------------------------------------------+
```

### 2.1 Core Workflows

#### A. Burst Ingestion Flow (Zero Timeout & Zero Payload Limit)
1. **Recommended Path (Direct-to-S3 Presigned Upload):**
   - Mobile app calls `POST /api/uploads/presign` (authenticated, <1 KB).
   - API Lambda returns a short-lived **S3 Presigned PUT URL** and an `upload_id`.
   - Mobile app uploads the compressed burst payload (`gzip` JSON or binary, even 50–100 MB+) **directly to S3**, bypassing API Gateway's 10 MB payload cap and 29-second timeout completely.
   - S3 automatically fires an event notification to **Amazon SQS (`ble-ingest-queue`)**.
2. **Backward-Compatible Path (`POST /api/packets`):**
   - For legacy app versions (under 10 MB payloads), FastAPI writes the raw payload directly to `s3://<bucket>/raw/...`, creates a tracking job item, pushes the S3 key to SQS, and returns **`202 Accepted` in < 100 ms**.
3. **Chunked Worker Processing:**
   - The **Ingest Worker Lambda** reads the S3 object in streaming chunks, validates and decodes 246-byte packets, and writes compact items to DynamoDB via `BatchWriteItem` (25 items per call).
   - If a massive file exceeds e.g. 5,000 packets, the worker splits byte offsets into sub-tasks on SQS so no single Lambda invocation ever approaches the 15-minute execution limit or memory ceiling.
   - Failed payloads automatically move to an **SQS Dead-Letter Queue (DLQ)** for inspection and replay.

#### B. Timeout-Free CSV Export Flow
1. User clicks **Export CSV** in `DataExport.jsx` (`POST /api/packets/datalogger/export`).
2. API writes an `EXPORT_JOB` record (`status: pending`), pushes parameters (`device_id`, `start_time`, `end_time`, `mode`) to `ble-export-queue`, and returns `{ job_id }` immediately.
3. **Export Worker Lambda** queries DynamoDB (or Athena for archived data), unpacks the 240-byte binary coordinates on the fly, streams rows into a temporary buffer, and performs a multipart upload to `s3://<bucket>/exports/{job_id}/export.csv`.
4. Worker updates the job record to `completed` with a **15-minute S3 Presigned GET URL**.
5. The dashboard polls `/api/jobs/{job_id}` and triggers direct browser download from S3—zero API timeout regardless of file size.

---

## 3. Data Modeling: DynamoDB + S3

### 3.1 Solving the 80-Row Bloat: 240-Byte Binary Packing
In the existing PostgreSQL schema, each 246-byte packet generates **80 rows** in `datalogger_points`. In DynamoDB, storing 80 items per packet would increase write costs and storage by **80x**.

Instead, each packet is stored as **one single DynamoDB item (< 1 KB)**:
- **240-Byte Binary Attribute (`points_bin`, DynamoDB type `B`)**: Stores all 80 signed 8-bit `(x, y, z)` coordinates packed contiguously (`80 * 3 = 240 bytes`).
- **On-the-fly Expansion**: When `DataLoggerViewer` or CSV Export requests a packet, the backend unpacks the 240 bytes into 80 `{ x, y, z }` objects in sub-millisecond time.
- **Result**: Over **90% reduction** in database size and write units compared to row-per-point storage.

### 3.2 DynamoDB Table Design

#### Table 1: `BleSense_Telemetry` (Billing: On-Demand)
| Key / Attribute | Type | Format / Example | Purpose |
| :--- | :--- | :--- | :--- |
| **`PK`** (Partition Key) | `S` | `DEV#12` | Groups all telemetry by `device_id` for fast device-level queries. |
| **`SK`** (Sort Key) | `S` | `TS#2026-12-08T09:15:00Z#00042` | Chronological range queries per device (`BETWEEN` start and end `recorded_at` timestamps). |
| `app_id` | `S` | `BLE_Sense_V2` | Source mobile/app identifier. |
| `recorded_at` | `S` | `2026-12-08T09:15:00Z` | Anchored to app's `ble_received_at` (`- 8s` per packet); falls back to server time for legacy apps. |
| `uploaded_at` | `S` | `2026-12-08T11:45:10Z` | Cloud ingestion UTC timestamp for audit & upload-delay tracking. |
| `packet_id_num` | `N` | `42` | Parsed 16-bit sequence number. |
| `total_packets` | `N` | `120` | Total expected packets in burst. |
| `points_bin` | `B` | `<240 bytes raw binary>` | Packed 80 XYZ signed 8-bit points. |
| `s3_raw_key` | `S` | `raw/2026/12/08/12/batch.json.gz` | Pointer to original raw payload in S3. |
| `ttl` | `N` | `1773000000` (Epoch seconds) | Auto-deletes hot items after 90 days (once archived to S3) at **$0 cost**. |

**Global Secondary Index (`DayOverviewIndex`)** — powers the "All Devices" Overview feed without full-table scans or single hot-partition bottlenecks:
- **`GSI1PK`**: `DAY#2026-12-08` (UTC date bucket distributes writes across days)
- **`GSI1SK`**: `TS#2026-12-08T09:15:00Z#DEV#12#00042`

#### Table 2: `BleSense_App` (Users, Tag Registry, Jobs)
| Entity | `PK` | `SK` | Key Attributes |
| :--- | :--- | :--- | :--- |
| **User** | `USER#{email}` | `PROFILE` | `user_id`, `username`, `hashed_password`, `is_active`, `is_verified`, `is_superuser`, tokens |
| **Tag Registry** | `TAGS` | `DEV#{device_id}` | `name`, `breed`, `location`, `weight`, `notes`, `updated_by`, `updated_at` (also serves `/api/packets/devices` without scanning telemetry!) |
| **Ingest Job** | `JOB#INGEST` | `{created_at}#{job_id}` | `status` (`pending`/`processed`/`failed`), `s3_key`, `packet_count`, `ttl` (14 days) |
| **Export Job** | `JOB#EXPORT` | `{job_id}` | `status`, `s3_export_key`, `download_url`, `ttl` (24 hours) |

### 3.3 Amazon S3 Storage & Lifecycle Strategy
| Prefix | Content | Lifecycle Policy |
| :--- | :--- | :--- |
| `raw/` | Compressed raw burst JSON (`gzip`) | Standard (0–30 days) -> **Glacier Instant Retrieval** (30+ days) |
| `archive/` | Daily/monthly **Apache Parquet** files | Standard-IA / Glacier; queryable anytime via **Amazon Athena** |
| `exports/` | Async user-requested CSV files | **Auto-expire & delete after 24 hours** |

---

## 4. Architecture Trade-Offs & Cost Analysis

### 4.1 DynamoDB + S3 vs. RDS PostgreSQL + S3
While **DynamoDB + S3 + Lambda** is ideal for trigger-based burst workloads, transitioning from SQLAlchemy introduces query design differences that must be planned:

| Dimension | DynamoDB + S3 + Lambda (Recommended for Burst) | RDS PostgreSQL (`BYTEA` + S3 + SQS) |
| :--- | :--- | :--- |
| **Idle Cost (No Triggers)** | **~$0 compute + ~$0.25/GB DB + $0.023/GB S3** | **~$14–$18/mo fixed DB** + **$12+/mo fixed EC2/Fargate** |
| **Burst Elasticity** | Scales instantly to thousands of writes/sec; zero DB connection exhaustion | Small RDS instances (`db.t4g.micro`, 1 GB RAM) can bottleneck under sudden bursts |
| **Storage Scaling** | Unlimited (S3 + DynamoDB auto-scale + free TTL expiry) | Requires RDS Storage Auto-Scaling + partition archival |
| **Pagination & Search** | **Cursor-based (`Next / Prev` via `LastEvaluatedKey`)**; no arbitrary SQL `OFFSET` or `LIKE '%text%'` | Full SQL `OFFSET` pagination, `LIKE` search, and multi-column sorting |
| **Code Migration Effort** | **High** — requires rewriting SQLAlchemy models/routers to `boto3` and updating UI pagination to cursor-based | **Low** — keeps ~90% of existing FastAPI + SQLAlchemy codebase |

### 4.2 Estimated Monthly AWS Cost (Trigger-Based Burst Workload)
Assuming **20 BLE devices** triggered daily, uploading **~2–5 million packets/month** (with 240B binary packing + 1 GSI):

| AWS Service | Usage Assumption | Est. Monthly Cost (USD) |
| :--- | :--- | :--- |
| **Amazon API Gateway (HTTP API)** | ~500K–1M API calls/mo (Presign + Dashboard) | ~$0.00 – $1.00 |
| **AWS Lambda (API + Workers)** | Covered largely by 1M req & 400K GB-s permanent Free Tier | ~$0.00 – $2.00 |
| **Amazon SQS** | < 1M requests/mo (First 1M free) | $0.00 |
| **Amazon DynamoDB (On-Demand)** | ~5–10M WRUs + ~2M RRUs + ~5 GB hot storage | ~$4.00 – $9.00 |
| **Amazon S3 (Raw + Exports + Web)** | ~20–50 GB compressed raw + static frontend | ~$0.50 – $1.50 |
| **Amazon CloudFront + SES** | Dashboard CDN + verification/reset emails | ~$0.00 – $1.00 |
| **Total Estimated Monthly Bill** | | **~$5.00 – $14.50 / month** |

> **Cost Trap Avoidance:** Do **not** deploy Lambda inside a private VPC subnet with a **NAT Gateway** (~$32/month fixed) or an **Application Load Balancer** (~$18/month fixed) unless strictly required. Using **API Gateway (HTTP API)** + public-endpoint IAM-authenticated Lambda communicating with DynamoDB/S3/SQS over AWS's managed backbone keeps fixed overhead at **$0/month**.

---

## 5. Required Code & Protocol Enhancements During Migration

Before or during AWS deployment, the following gaps identified in `Rohit-Singh-tech/Ble-Sense` must be resolved:

1. **Secure All Telemetry & System Endpoints:**
   - Add API Key / Device Token (or Cognito/JWT) validation to `POST /api/packets`, `POST /api/packets/datalogger`, and `POST /api/uploads/presign`.
   - Enforce JWT authentication on `GET /api/packets`, `/raw`, `/processed`, and `/export/csv`.
   - Remove unauthenticated `/api/system/tunnel` and `cleanup-database` endpoints (obsolete on AWS).
2. **Eliminate Hardcoded Secrets:**
   - Remove plaintext Render/local PostgreSQL credentials from `sync_render_to_local.py` and default secrets from `config.py`.
   - Load `SECRET_KEY`, API keys, and SES configuration via **AWS Secrets Manager** or **SSM Parameter Store**.
3. **Fix Binary Protocol Documentation & Tail Validation:**
   - Align documentation and decoder: `packet_processor.py` parses `chunk[0..1]` as `packet_id_num` (little-endian), `chunk[2]` as `device_id`, `chunk[3:243]` as 80 XYZ points, and `chunk[243..244]` as `total_packets`.
   - Explicitly validate tail byte `chunk[245] == 0xFE` and route corrupted chunks to SQS DLQ / error logs instead of silently decoding misaligned bytes.
4. **Timestamp Strategy — Finalized Decision (Alternative 1: App BLE Receive Time):**
   - **Zero BLE Firmware Change:** The 246-byte BLE binary array remains 100% untouched.
   - **Mobile App JSON Contract:** When a BLE dump finishes transferring to the phone, the Android app immediately saves the phone's local UTC time as `ble_received_at` (or sets the top-level JSON `timestamp` at BLE-receive time rather than HTTP upload time).
   - **Dual Timestamps & Immutable Keys:** The AWS worker stores both `recorded_at` (`ble_received_at - k * 8s`, falling back to server UTC only for legacy app versions) and `uploaded_at` (cloud ingestion time for audit).
   - **No Historical Key Shifting:** Existing DynamoDB Sort Keys are never shifted backward on collision; duplicate retransmissions are handled via idempotent keys / batch deduplication. *(Note: Future firmware v2 can optionally append a 4-byte `age_seconds` footer if buffer-full idle gaps also need tracking.)*
5. **Replace Gmail SMTP with Amazon SES:**
   - Replace `smtplib` Gmail credentials in `backend/app/services/email.py` with `boto3.client('ses')` to avoid Google App Password blocks and daily sending caps.
6. **Frontend Adjustments (`web-dashboard/`):**
   - Update `Overview.jsx`, `QueueMonitor.jsx`, and `DataLoggerViewer.jsx` from offset page numbers (`page=1,2,3`) to cursor-based pagination (`Next / Previous` + date-range filters).
   - Update `DataExport.jsx` to initiate an async export job and download via S3 Presigned URL.
   - Remove unused `mongodb` dependency from `web-dashboard/package.json` and remove `api.js` Cloudflare tunnel failover logic.
   - Upgrade `Analytics.jsx` to query time-bucketed device summaries instead of only charting the current 10-row page state.

---

## 6. Phased AWS Migration Roadmap

### Phase 1: Infrastructure as Code (Days 1–2)
- Define AWS resources using **AWS SAM** or **Terraform**:
  - S3 Buckets (`blesense-data`, `blesense-web`) with CORS & Lifecycle rules
  - SQS Queues (`ble-ingest-queue`, `ble-export-queue`) + Dead-Letter Queues
  - DynamoDB Tables (`BleSense_Telemetry`, `BleSense_App`) with `DayOverviewIndex` GSI & TTL enabled
  - HTTP API Gateway + Lambda functions (`api-fn`, `ingest-worker-fn`, `export-worker-fn`)
  - CloudFront distribution + ACM SSL certificate + Amazon SES verified sender

### Phase 2: Backend & Protocol Refactoring (Days 3–5)
- Implement `boto3` repository layer replacing SQLAlchemy models in `backend/app/`.
- Implement 240-byte binary packing/unpacking helper (`struct` / `bytes`).
- Add `POST /api/uploads/presign`, SQS chunked worker, and async S3 CSV export job.
- Add `pytest` + `moto` unit/integration tests for binary decoding, timestamp calculation, auth, and DynamoDB queries.

### Phase 3: Historical Data Migration (Day 6)
- Export existing Render PostgreSQL data:
  - Compress historical raw packets and upload to S3 `raw/` & `archive/`.
  - Transform `datalogger_headers` + `datalogger_points` into 1-item-per-packet (240B `points_bin`) and batch-load into `BleSense_Telemetry`.
  - Migrate `users` and `tag_registry` into `BleSense_App`.

### Phase 4: Frontend Update, Cutover & Cleanup (Day 7)
- Update `web-dashboard` API client (`VITE_API_URL`) and cursor/async-export UI.
- Deploy Vite `dist/` to S3 + invalidate CloudFront cache.
- Point mobile app to the new AWS API endpoint, monitor CloudWatch Logs & SQS DLQ for 48 hours, and retire Render + local tunnel scripts.

# BLE Sense Android App — AWS Serverless Integration Guide
 
**Target Backend:** BLE Sense AWS Serverless API (`ap-south-1` / Mumbai)  
**Base URL:** `https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com`  
**Swagger Docs:** `https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com/docs`  

---

## 1. Review of Your Current Upload Changes

Your recent update (`SensorPacket` with nullable `timestamp` + compact JSON body) works well for reducing payload overhead, and the JSON array format (`data.type`, `data.appId`, `data.packetId`, `data.totalPackets`, `data.deviceId`, `data.rawData`) is compatible with the new AWS backend.

However, because the AWS backend runs on **stateless AWS Lambda + Amazon SQS** (instead of a single stateful Render process), **3 small adjustments** are required in the Android app before pointing to AWS:

| # | Current Behavior | Issue on AWS Serverless | Required Fix in Android App |
| :--- | :--- | :--- | :--- |
| **1** | `X-Upload-Time` sent **only on Chunk 0** (`index == 0`) | Chunks `1..N` arrive as separate HTTP requests on different Lambda/SQS workers. Without the header, Chunks `1..N` lose the session anchor time and collide/drift. | Send `X-Upload-Time` on **every chunk (`0..N`)**. |
| **2** | `X-Upload-Time` captured on **"Upload to Dashboard" click** | If a field user transfers BLE data at 10:00 AM offline and clicks Upload at 2:30 PM, timestamps shift by 4.5 hours. | Capture `X-Upload-Time` from the locally saved **`SensorData.DataLoggerData.timestamp`** (BLE receive time), not button-click `now()`. |
| **3** | No ingestion auth header | AWS ingestion endpoints reject unauthenticated traffic with `401 Unauthorized`. | Add **`X-API-Key`** header on every upload request (value shared separately; do not commit to Git). |

---

## 2. Exact Request Format Expected by AWS

### Option A: Standard Chunked Upload (`POST /api/packets`) — Payloads `< 10 MB`
Send the exact same headers on **every chunk (`0..N`)**:

```http
POST https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com/api/packets
Content-Type: application/json
X-API-Key: <INGESTION_API_KEY>
X-Upload-Time: 2026-12-10T10:00:00.123+05:30
```

**Body (same across Chunks `0..N`):**
```json
[
  {
    "data": {
      "type": "DataLogger",
      "appId": "<device-app-id>",
      "packetId": 1,
      "totalPackets": 500,
      "deviceId": "11",
      "rawData": "01 00 11 ..."
    }
  }
]
```

**Response (`202 Accepted` in `< 100 ms` — no more timeouts!):**
```json
{
  "status": "accepted",
  "message": "Payload stored in S3 and queued for asynchronous processing",
  "job_id": "d6020177-8ca2-40bb-b96c-1dbbeb3f3c31",
  "s3_key": "raw/direct/2026/12/10/d6020177-8ca2-40bb-b96c-1dbbeb3f3c31.json.gz"
}
```

> **Note on `X-Local-Uploaded`:** You can remove `X-Local-Uploaded: true` when pointing to AWS, since AWS handles all ingestion + archival directly without local PC tunnel mirroring.

---

### Option B: Direct-to-S3 Upload (`POST /api/uploads/presign`) — Recommended for Huge Bursts (`> 10 MB`)
AWS API Gateway has a **10 MB max HTTP body limit**. If an upload session ever sends a single large payload above 10 MB (instead of chunking), use the 2-step S3 presigned flow:

1. **Step 1 — Request Presigned URL:**
   ```http
   POST https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com/api/uploads/presign
   Content-Type: application/json
   X-API-Key: <INGESTION_API_KEY>
   ```
   ```json
   {
     "device_id": "11",
     "app_id": "<device-app-id>",
     "content_type": "application/json",
     "is_gzipped": true,
     "ble_received_at": "2026-12-10T10:00:00.123+05:30"
   }
   ```
   Returns `{ "job_id": "...", "upload_url": "https://...", "s3_key": "...", "expires_in": 900 }`.

2. **Step 2 — Upload Payload Directly to `upload_url`:**
   ```http
   PUT <upload_url>
   Content-Type: application/json
   ```
   *(Send raw/gzipped JSON array directly to S3. Do **not** include `X-API-Key` on the S3 `PUT` request — the presigned signature is already in the URL.)*

---

## 3. How Timestamps Are Reconstructed on AWS (Collision-Free)

With `X-Upload-Time` (from `DataLoggerData.timestamp`) present on every chunk alongside `packetId` and `totalPackets`:
- The backend anchors the **end of the BLE dump** (`totalPackets`) to `X-Upload-Time`.
- Each packet's `recorded_at` is computed deterministically:
  $$\text{recorded\_at} = \text{X-Upload-Time} - (\text{totalPackets} - \text{packetId}) \times 8\text{ seconds}$$
- **Why this matters:** Even if Chunk 0, Chunk 1, and Chunk 2 are processed concurrently or out-of-order by SQS workers, every packet lands on its **exact, unique timestamp** with zero collisions and zero historical shifting.

---

## 4. Quick Action Checklist for Android (`BackendService.kt`, `DataLoggerHandler.kt`, `DataLoggerScreen.kt`)

- [ ] Point base URL to `https://pfo7aw3g62.execute-api.ap-south-1.amazonaws.com` (and treat `202 Accepted` as success alongside `200`/`201`).
- [ ] Attach `X-API-Key: <INGESTION_API_KEY>` (stored in `local.properties` / `BuildConfig`, not hardcoded in public Git).
- [ ] Send `X-Upload-Time` on **all chunks (`0..N`)** of an upload session, not just `index == 0`.
- [ ] Source `X-Upload-Time` from the session's saved `SensorData.DataLoggerData.timestamp` (BLE receive time) in ISO-8601 format (`yyyy-MM-dd'T'HH:mm:ss.SSSXXX` or UTC `Z`), instead of button-click time.
- [ ] Keep chunk sizes well under `10 MB` (e.g., 100–500 packets per chunk) when using `POST /api/packets`, or use `POST /api/uploads/presign` for single large dumps.

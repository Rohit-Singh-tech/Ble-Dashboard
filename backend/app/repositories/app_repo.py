import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from boto3.dynamodb.conditions import Key
from app.config import settings
from app.db.aws_clients import get_app_table
from app.security import get_password_hash


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AppRepository:
    """Repository for BleSense_App DynamoDB table (Users, TagRegistry, Devices, Jobs)."""

    def __init__(self, table=None):
        self._table = table

    @property
    def table(self):
        return self._table or get_app_table()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        res = self.table.get_item(Key={"PK": f"USER#{email.lower()}", "SK": "PROFILE"})
        return res.get("Item")

    def list_users(self) -> List[Dict[str, Any]]:
        res = self.table.query(
            IndexName="StatusIndex",
            KeyConditionExpression=Key("GSI1PK").eq("USER_DIR"),
        )
        return res.get("Items", [])

    def get_user_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        if "@" in identifier:
            user = self.get_user_by_email(identifier)
            if user:
                return user
        for u in self.list_users():
            if u.get("username") == identifier or u.get("email") == identifier.lower():
                return u
        return None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        for u in self.list_users():
            if u.get("user_id") == user_id:
                return u
        return None

    def get_user_by_token(self, field_name: str, token_val: str) -> Optional[Dict[str, Any]]:
        for u in self.list_users():
            if u.get(field_name) == token_val:
                return u
        return None

    def create_user(
        self,
        username: str,
        email: str,
        password: str,
        is_active: bool = False,
        is_verified: bool = False,
        is_superuser: bool = False,
        verification_token: Optional[str] = None,
        auth_provider: str = "local",
        hashed_password: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = str(uuid.uuid4())
        now = _now_iso()
        item = {
            "PK": f"USER#{email.lower()}",
            "SK": "PROFILE",
            "GSI1PK": "USER_DIR",
            "GSI1SK": user_id,
            "user_id": user_id,
            "username": username,
            "email": email.lower(),
            "hashed_password": hashed_password or get_password_hash(password),
            "is_active": is_active,
            "is_verified": is_verified,
            "is_superuser": is_superuser,
            "auth_provider": auth_provider,
            "verification_token": verification_token,
            "reset_token": None,
            "created_at": now,
            "updated_at": now,
        }
        self.table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(PK)",
        )
        return item

    def save_pending_signup(
        self,
        email: str,
        username: str,
        has_explicit_username: bool,
        hashed_password: str,
        otp_hash: str,
        expires_at: int,
    ) -> Dict[str, Any]:
        """Store a pending registration OTP challenge without creating a user profile."""
        item = {
            "PK": f"SIGNUP_OTP#{email.lower()}",
            "SK": "PENDING",
            "email": email.lower(),
            "username": username,
            "has_explicit_username": has_explicit_username,
            "hashed_password": hashed_password,
            "otp_hash": otp_hash,
            "expires_at": expires_at,
            "attempts": 0,
            "created_at": _now_iso(),
        }
        self.table.put_item(Item=item)
        return item

    def get_pending_signup(self, email: str) -> Optional[Dict[str, Any]]:
        """Fetch an unverified pending signup challenge by email."""
        res = self.table.get_item(Key={"PK": f"SIGNUP_OTP#{email.lower()}", "SK": "PENDING"})
        return res.get("Item")

    def increment_pending_signup_attempts(self, email: str, attempts: int) -> None:
        """Record an invalid signup OTP attempt count."""
        self.table.update_item(
            Key={"PK": f"SIGNUP_OTP#{email.lower()}", "SK": "PENDING"},
            UpdateExpression="SET #a = :v",
            ExpressionAttributeNames={"#a": "attempts"},
            ExpressionAttributeValues={":v": attempts},
        )

    def delete_pending_signup(self, email: str) -> None:
        """Delete a completed or stale pending signup challenge."""
        self.table.delete_item(Key={"PK": f"SIGNUP_OTP#{email.lower()}", "SK": "PENDING"})

    def update_user(self, email: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        updates = {**updates, "updated_at": _now_iso()}
        expr_parts = []
        attr_names = {}
        attr_vals = {}
        for idx, (k, v) in enumerate(updates.items()):
            nk = f"#k{idx}"
            vk = f":v{idx}"
            expr_parts.append(f"{nk} = {vk}")
            attr_names[nk] = k
            attr_vals[vk] = v
        res = self.table.update_item(
            Key={"PK": f"USER#{email.lower()}", "SK": "PROFILE"},
            UpdateExpression="SET " + ", ".join(expr_parts),
            ExpressionAttributeNames=attr_names,
            ExpressionAttributeValues=attr_vals,
            ReturnValues="ALL_NEW",
        )
        return res.get("Attributes", {})

    def delete_user(self, email: str) -> None:
        self.table.delete_item(Key={"PK": f"USER#{email.lower()}", "SK": "PROFILE"})

    def ensure_default_admin(self) -> None:
        """Idempotently seed default admin user on startup if missing."""
        existing = self.get_user_by_email(settings.DEFAULT_ADMIN_EMAIL)
        if not existing:
            try:
                self.create_user(
                    username=settings.DEFAULT_ADMIN_USERNAME,
                    email=settings.DEFAULT_ADMIN_EMAIL,
                    password=settings.DEFAULT_ADMIN_PASSWORD,
                    is_active=True,
                    is_verified=True,
                    is_superuser=True,
                )
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Tag Registry & Seen Devices
    # ------------------------------------------------------------------
    def list_tags(self) -> List[Dict[str, Any]]:
        res = self.table.query(KeyConditionExpression=Key("PK").eq("TAGS"))
        return res.get("Items", [])

    def upsert_tag(self, data: Dict[str, Any], actor_id: str) -> Dict[str, Any]:
        dev_id = str(data["device_id"])
        existing = self.table.get_item(Key={"PK": "TAGS", "SK": f"DEV#{dev_id}"}).get("Item")
        now = _now_iso()
        item = {
            "PK": "TAGS",
            "SK": f"DEV#{dev_id}",
            "device_id": dev_id,
            "name": data["name"],
            "breed": data.get("breed"),
            "location": data.get("location"),
            "weight": data.get("weight"),
            "notes": data.get("notes"),
            "created_by": existing.get("created_by") if existing else actor_id,
            "updated_by": actor_id,
            "created_at": existing.get("created_at") if existing else now,
            "updated_at": now,
        }
        self.table.put_item(Item=item)
        self.register_seen_devices([dev_id])
        return item

    def delete_tag(self, device_id: str) -> bool:
        key = {"PK": "TAGS", "SK": f"DEV#{device_id}"}
        if not self.table.get_item(Key=key).get("Item"):
            return False
        self.table.delete_item(Key=key)
        return True

    def register_seen_devices(self, device_ids: List[str]) -> None:
        now = _now_iso()
        unique_ids = {str(d) for d in device_ids if d}
        if not unique_ids:
            return
        with self.table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
            for dev_id in unique_ids:
                batch.put_item(
                    Item={
                        "PK": "DEVICES",
                        "SK": f"DEV#{dev_id}",
                        "device_id": dev_id,
                        "last_seen_at": now,
                    }
                )

    def list_device_ids(self) -> List[str]:
        seen = self.table.query(KeyConditionExpression=Key("PK").eq("DEVICES")).get("Items", [])
        tags = self.list_tags()
        ids = {item["device_id"] for item in seen if "device_id" in item}
        ids.update(item["device_id"] for item in tags if "device_id" in item)
        return sorted(ids, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))

    def register_seen_apps(self, app_ids: List[str]) -> None:
        now = _now_iso()
        unique_ids = {str(a) for a in app_ids if a and str(a) != "Unknown"}
        if not unique_ids:
            return
        with self.table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
            for app_id in unique_ids:
                batch.put_item(
                    Item={
                        "PK": "APPS",
                        "SK": f"APP#{app_id}",
                        "app_id": app_id,
                        "last_seen_at": now,
                    }
                )

    def list_app_ids(self) -> List[str]:
        seen = self.table.query(KeyConditionExpression=Key("PK").eq("APPS")).get("Items", [])
        ids = {item["app_id"] for item in seen if item.get("app_id")}
        return sorted(ids)

    def sync_seen_apps(self, active_app_ids: List[str]) -> None:
        """Keep PK='APPS' entries synchronized with app_ids that currently have telemetry data."""
        active_set = {str(a) for a in active_app_ids if a and str(a) != "Unknown"}
        existing = self.table.query(KeyConditionExpression=Key("PK").eq("APPS")).get("Items", [])
        existing_set = {item["app_id"] for item in existing if item.get("app_id")}

        for stale_id in existing_set - active_set:
            self.table.delete_item(Key={"PK": "APPS", "SK": f"APP#{stale_id}"})

        missing = sorted(active_set - existing_set)
        if missing:
            self.register_seen_apps(missing)

    def is_sources_backfilled(self) -> bool:
        res = self.table.get_item(Key={"PK": "APPS", "SK": "META#BACKFILLED"})
        return bool(res.get("Item"))

    def mark_sources_backfilled(self) -> None:
        self.table.put_item(
            Item={
                "PK": "APPS",
                "SK": "META#BACKFILLED",
                "updated_at": _now_iso(),
            }
        )

    # ------------------------------------------------------------------
    # Ingest & Export Job Tracking (with DynamoDB TTL auto-cleanup)
    # ------------------------------------------------------------------
    def create_job(
        self,
        job_type: str,
        status: str = "pending",
        s3_key: Optional[str] = None,
        job_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        jid = job_id or str(uuid.uuid4())
        now = _now_iso()
        ttl_seconds = (
            settings.EXPORT_TTL_HOURS * 3600
            if job_type == "EXPORT"
            else settings.JOB_TTL_DAYS * 86400
        )
        item = {
            "PK": f"JOB#{job_type}",
            "SK": jid,
            "GSI1PK": f"JOB#{job_type}",
            "GSI1SK": f"{now}#{jid}",
            "job_id": jid,
            "job_type": job_type,
            "status": status,
            "s3_key": s3_key,
            "created_at": now,
            "updated_at": now,
            "ttl": int(time.time()) + ttl_seconds,
            "metadata": metadata or {},
        }
        self.table.put_item(Item=item)
        return item

    def get_job(self, job_type: str, job_id: str) -> Optional[Dict[str, Any]]:
        res = self.table.get_item(Key={"PK": f"JOB#{job_type}", "SK": job_id})
        return res.get("Item")

    def update_job(self, job_type: str, job_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        updates = {**updates, "updated_at": _now_iso()}
        expr_parts = []
        attr_names = {}
        attr_vals = {}
        for idx, (k, v) in enumerate(updates.items()):
            nk = f"#k{idx}"
            vk = f":v{idx}"
            expr_parts.append(f"{nk} = {vk}")
            attr_names[nk] = k
            attr_vals[vk] = v
        res = self.table.update_item(
            Key={"PK": f"JOB#{job_type}", "SK": job_id},
            UpdateExpression="SET " + ", ".join(expr_parts),
            ExpressionAttributeNames=attr_names,
            ExpressionAttributeValues=attr_vals,
            ReturnValues="ALL_NEW",
        )
        return res.get("Attributes", {})

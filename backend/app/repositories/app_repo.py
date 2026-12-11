import base64
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from boto3.dynamodb.conditions import Attr, Key
from app.config import settings
from app.db.aws_clients import get_app_table
from app.security import get_password_hash


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _encode_cursor(lek: Optional[Dict[str, Any]]) -> Optional[str]:
    if not lek:
        return None
    return base64.urlsafe_b64encode(json.dumps(lek).encode("utf-8")).decode("utf-8")


def _decode_cursor(cursor: Optional[str]) -> Optional[Dict[str, Any]]:
    if not cursor:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode("utf-8")).decode("utf-8"))
    except Exception:
        return None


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
            "hashed_password": get_password_hash(password),
            "is_active": is_active,
            "is_verified": is_verified,
            "is_superuser": is_superuser,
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

    def list_jobs(
        self,
        job_type: str = "INGEST",
        status_filter: Optional[str] = None,
        limit: int = 20,
        cursor: Optional[str] = None,
        sort_order: str = "desc",
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        kwargs: Dict[str, Any] = {
            "IndexName": "StatusIndex",
            "KeyConditionExpression": Key("GSI1PK").eq(f"JOB#{job_type}"),
            "ScanIndexForward": sort_order == "asc",
            "Limit": limit,
        }
        if status_filter and status_filter != "All":
            kwargs["FilterExpression"] = Attr("status").eq(status_filter)
        lek = _decode_cursor(cursor)
        if lek:
            kwargs["ExclusiveStartKey"] = lek

        res = self.table.query(**kwargs)
        return res.get("Items", []), _encode_cursor(res.get("LastEvaluatedKey"))

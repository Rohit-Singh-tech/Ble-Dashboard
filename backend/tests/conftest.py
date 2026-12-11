import copy
import io
import os
import sys
from typing import Any, Dict, List, Optional
import pytest
from boto3.dynamodb.conditions import ConditionBase

# Ensure backend/ is importable and test env is active before app imports
BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-key"
os.environ["INGESTION_API_KEY"] = "test-device-api-key"
os.environ["DATA_BUCKET_NAME"] = "blesense-data-test"
os.environ["TELEMETRY_TABLE_NAME"] = "BleSense_Telemetry_test"
os.environ["APP_TABLE_NAME"] = "BleSense_App_test"
os.environ["INGEST_QUEUE_URL"] = "https://sqs.test/ingest"
os.environ["EXPORT_QUEUE_URL"] = "https://sqs.test/export"


def _eval_condition(cond: ConditionBase, item: Dict[str, Any]) -> bool:
    expr = cond.get_expression()
    op = expr["operator"]
    vals = expr["values"]

    if op == "AND":
        return all(_eval_condition(v, item) for v in vals)
    if op == "OR":
        return any(_eval_condition(v, item) for v in vals)
    if op == "NOT":
        return not _eval_condition(vals[0], item)

    field = vals[0].name
    if field not in item:
        return False
    actual = item[field]
    if op == "=":
        return actual == vals[1]
    if op == "<=":
        return actual <= vals[1]
    if op == ">=":
        return actual >= vals[1]
    if op == "<":
        return actual < vals[1]
    if op == ">":
        return actual > vals[1]
    if op == "BETWEEN":
        return vals[1] <= actual <= vals[2]
    raise NotImplementedError(f"Unsupported condition operator: {op}")


class _FakeBatchWriter:
    def __init__(self, table: "FakeDynamoTable"):
        self.table = table

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def put_item(self, Item: Dict[str, Any]):
        self.table.put_item(Item=Item)


class FakeDynamoTable:
    def __init__(self, gsi_map: Optional[Dict[str, tuple]] = None):
        self.items: Dict[tuple, Dict[str, Any]] = {}
        self.gsi_map = gsi_map or {}

    def put_item(self, Item: Dict[str, Any], ConditionExpression: Optional[str] = None):
        key = (Item["PK"], Item["SK"])
        if ConditionExpression == "attribute_not_exists(PK)" and key in self.items:
            raise ValueError("ConditionalCheckFailedException")
        self.items[key] = copy.deepcopy(Item)
        return {}

    def get_item(self, Key: Dict[str, Any]):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": copy.deepcopy(item)} if item else {}

    def delete_item(self, Key: Dict[str, Any]):
        self.items.pop((Key["PK"], Key["SK"]), None)
        return {}

    def update_item(
        self,
        Key: Dict[str, Any],
        UpdateExpression: str,
        ExpressionAttributeNames: Dict[str, str],
        ExpressionAttributeValues: Dict[str, Any],
        ReturnValues: str = "NONE",
    ):
        item = self.items.get((Key["PK"], Key["SK"]), {"PK": Key["PK"], "SK": Key["SK"]})
        assigns = UpdateExpression.replace("SET ", "", 1).split(",")
        for assign in assigns:
            lhs, rhs = [p.strip() for p in assign.split("=")]
            field = ExpressionAttributeNames.get(lhs, lhs)
            val = ExpressionAttributeValues[rhs]
            item[field] = val
        self.items[(Key["PK"], Key["SK"])] = item
        return {"Attributes": copy.deepcopy(item)}

    def batch_writer(self, overwrite_by_pkeys=None):
        return _FakeBatchWriter(self)

    def query(
        self,
        KeyConditionExpression: ConditionBase,
        IndexName: Optional[str] = None,
        FilterExpression: Optional[ConditionBase] = None,
        ScanIndexForward: bool = True,
        Limit: Optional[int] = None,
        ExclusiveStartKey: Optional[Dict[str, Any]] = None,
        Select: Optional[str] = None,
        ProjectionExpression: Optional[str] = None,
    ):
        pk_field, sk_field = self.gsi_map.get(IndexName, ("PK", "SK"))
        matched = [
            copy.deepcopy(it)
            for it in self.items.values()
            if _eval_condition(KeyConditionExpression, it)
        ]
        if FilterExpression is not None:
            matched = [it for it in matched if _eval_condition(FilterExpression, it)]

        matched.sort(key=lambda it: (it.get(pk_field, ""), it.get(sk_field, "")), reverse=not ScanIndexForward)

        start_idx = 0
        if ExclusiveStartKey:
            for idx, it in enumerate(matched):
                if it.get("PK") == ExclusiveStartKey.get("PK") and it.get("SK") == ExclusiveStartKey.get("SK"):
                    start_idx = idx + 1
                    break

        sliced = matched[start_idx : start_idx + Limit] if Limit else matched[start_idx:]
        lek = None
        if Limit and (start_idx + Limit) < len(matched) and sliced:
            last = sliced[-1]
            lek = {"PK": last["PK"], "SK": last["SK"]}
            if IndexName:
                lek[pk_field] = last[pk_field]
                lek[sk_field] = last[sk_field]

        if Select == "COUNT":
            resp: Dict[str, Any] = {"Count": len(sliced)}
        else:
            resp = {"Items": sliced}
        if lek:
            resp["LastEvaluatedKey"] = lek
        return resp


class FakeS3Client:
    def __init__(self):
        self.objects: Dict[tuple, Dict[str, Any]] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs):
        self.objects[(Bucket, Key)] = {"Body": Body, **kwargs}
        return {}

    def get_object(self, Bucket: str, Key: str):
        obj = self.objects[(Bucket, Key)]
        return {
            "Body": io.BytesIO(obj["Body"]),
            "ContentEncoding": obj.get("ContentEncoding"),
        }

    def generate_presigned_url(self, ClientMethod: str, Params: Dict[str, Any], ExpiresIn: int = 900):
        return f"https://s3.test/{Params['Bucket']}/{Params['Key']}?method={ClientMethod}&exp={ExpiresIn}"


class FakeSQSClient:
    def __init__(self):
        self.messages: List[Dict[str, str]] = []

    def send_message(self, QueueUrl: str, MessageBody: str):
        self.messages.append({"QueueUrl": QueueUrl, "MessageBody": MessageBody})
        return {"MessageId": f"msg-{len(self.messages)}"}


@pytest.fixture()
def aws_fakes(monkeypatch):
    app_table = FakeDynamoTable(gsi_map={"StatusIndex": ("GSI1PK", "GSI1SK")})
    telemetry_table = FakeDynamoTable(gsi_map={"DayOverviewIndex": ("GSI1PK", "GSI1SK")})
    s3_client = FakeS3Client()
    sqs_client = FakeSQSClient()

    from app.db import aws_clients
    from app.repositories import app_repo, telemetry_repo
    from app.routers import datalogger, packets, uploads
    from app.workers import export_worker, ingest_worker

    for mod in (aws_clients, app_repo, telemetry_repo, uploads, packets, datalogger, ingest_worker, export_worker):
        if hasattr(mod, "get_app_table"):
            monkeypatch.setattr(mod, "get_app_table", lambda: app_table)
        if hasattr(mod, "get_telemetry_table"):
            monkeypatch.setattr(mod, "get_telemetry_table", lambda: telemetry_table)
        if hasattr(mod, "get_s3_client"):
            monkeypatch.setattr(mod, "get_s3_client", lambda: s3_client)
        if hasattr(mod, "get_sqs_client"):
            monkeypatch.setattr(mod, "get_sqs_client", lambda: sqs_client)

    return {
        "app_table": app_table,
        "telemetry_table": telemetry_table,
        "s3": s3_client,
        "sqs": sqs_client,
    }

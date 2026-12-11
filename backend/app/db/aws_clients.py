from functools import lru_cache
import boto3
from app.config import settings


def _client_kwargs() -> dict:
    kwargs = {"region_name": settings.AWS_REGION}
    if settings.AWS_ENDPOINT_URL:
        kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL
    return kwargs


@lru_cache(maxsize=1)
def get_dynamodb_resource():
    return boto3.resource("dynamodb", **_client_kwargs())


@lru_cache(maxsize=1)
def get_s3_client():
    return boto3.client("s3", **_client_kwargs())


@lru_cache(maxsize=1)
def get_sqs_client():
    return boto3.client("sqs", **_client_kwargs())


@lru_cache(maxsize=1)
def get_ses_client():
    return boto3.client("ses", **_client_kwargs())


def get_telemetry_table():
    return get_dynamodb_resource().Table(settings.TELEMETRY_TABLE_NAME)


def get_app_table():
    return get_dynamodb_resource().Table(settings.APP_TABLE_NAME)

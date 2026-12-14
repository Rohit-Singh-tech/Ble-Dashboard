import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables (AWS SAM / local .env)."""

    ENVIRONMENT: str = "dev"
    AWS_REGION: str = os.getenv("AWS_REGION", "ap-south-1")
    AWS_ENDPOINT_URL: str = ""  # Optional override for LocalStack / DynamoDB Local

    # AWS Resource Names (injected by template.yaml)
    DATA_BUCKET_NAME: str = "blesense-data-dev"
    TELEMETRY_TABLE_NAME: str = "BleSense_Telemetry_dev"
    APP_TABLE_NAME: str = "BleSense_App_dev"
    INGEST_QUEUE_URL: str = ""
    EXPORT_QUEUE_URL: str = ""

    # Security
    JWT_SECRET_KEY: str = "dev-only-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    INGESTION_API_KEY: str = "dev-only-ingestion-api-key"
    GOOGLE_CLIENT_ID: str = ""

    # Email (SMTP / Amazon SES)
    SES_FROM_EMAIL: str = "noreply@example.com"
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    FRONTEND_URL: str = "http://localhost:5173"

    # Initial Admin Seed
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_EMAIL: str = "admin@example.com"
    DEFAULT_ADMIN_PASSWORD: str = "AdminChangeMe123!"

    # Retention & Processing
    TELEMETRY_TTL_DAYS: int = 90
    JOB_TTL_DAYS: int = 14
    EXPORT_TTL_HOURS: int = 24
    STRICT_TAIL_CHECK: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

import logging
from botocore.exceptions import ClientError
from app.config import settings
from app.db.aws_clients import get_ses_client

logger = logging.getLogger("email_service")


def _send_ses_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """Send transactional email via Amazon SES (logs cleanly if SES is unconfigured locally)."""
    if settings.ENVIRONMENT == "test" or not settings.SES_FROM_EMAIL or settings.SES_FROM_EMAIL == "noreply@example.com":
        logger.info("[DEV EMAIL] To=%s | Subject=%s | Body=%s", to_email, subject, text_body)
        return True

    try:
        ses = get_ses_client()
        ses.send_email(
            Source=settings.SES_FROM_EMAIL,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Text": {"Data": text_body, "Charset": "UTF-8"},
                    "Html": {"Data": html_body, "Charset": "UTF-8"},
                },
            },
        )
        return True
    except ClientError as exc:
        logger.error("Amazon SES failed to send email to %s: %s", to_email, exc)
        return False


def send_verification_email(to_email: str, username: str, token: str) -> bool:
    verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/api/auth/verify-email?token={token}"
    subject = "Verify your BLE Sense account"
    text_body = f"Hi {username},\n\nVerify your account using this link:\n{verify_url}\n"
    html_body = (
        f"<p>Hi <strong>{username}</strong>,</p>"
        f"<p>Click below to verify your BLE Sense account:</p>"
        f'<p><a href="{verify_url}">Verify Email</a></p>'
    )
    return _send_ses_email(to_email, subject, html_body, text_body)


def send_password_reset_email(to_email: str, username: str, token: str) -> bool:
    reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/?token={token}#reset-password"
    subject = "Reset your BLE Sense password"
    text_body = f"Hi {username},\n\nReset your password using this link:\n{reset_url}\n"
    html_body = (
        f"<p>Hi <strong>{username}</strong>,</p>"
        f"<p>Click below to reset your password:</p>"
        f'<p><a href="{reset_url}">Reset Password</a></p>'
    )
    return _send_ses_email(to_email, subject, html_body, text_body)

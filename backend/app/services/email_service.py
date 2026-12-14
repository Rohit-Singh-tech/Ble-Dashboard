from email.message import EmailMessage
import logging
import smtplib
from botocore.exceptions import ClientError
from app.config import settings
from app.db.aws_clients import get_ses_client

logger = logging.getLogger("email_service")


def _send_smtp_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """Send transactional email via SMTP (e.g., Gmail App Password) using STARTTLS."""
    smtp_user = (settings.SMTP_USERNAME or settings.SES_FROM_EMAIL or "").strip()
    smtp_password = "".join((settings.SMTP_PASSWORD or "").split())
    if not smtp_user or smtp_user == "noreply@example.com" or not smtp_password:
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"BLE Sense <{smtp_user}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.error("SMTP failed to send email to %s via %s: %s", to_email, settings.SMTP_HOST, exc)
        return False


def _send_ses_email(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    """Send transactional email via SMTP (when configured) or Amazon SES."""
    if settings.ENVIRONMENT == "test":
        logger.info("[DEV EMAIL] To=%s | Subject=%s | Body=%s", to_email, subject, text_body)
        return True

    if (settings.SMTP_PASSWORD or "").strip():
        return _send_smtp_email(to_email, subject, html_body, text_body)

    if not settings.SES_FROM_EMAIL or settings.SES_FROM_EMAIL == "noreply@example.com":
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


def _send_otp_email(
    to_email: str,
    username: str,
    otp: str,
    subject: str,
    heading: str,
    intro: str,
    ignore_note: str,
) -> bool:
    """Send a styled 6-digit OTP transactional email valid for 10 minutes."""
    text_body = (
        f"Hi {username},\n\n"
        f"{intro} {otp}\n\n"
        f"This code expires in 10 minutes. {ignore_note}\n"
    )
    html_body = (
        f'<div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;'
        f'background:#0f172a;color:#e2e8f0;border-radius:12px;border:1px solid #1e293b;">'
        f'<h2 style="margin:0 0 12px;color:#ffffff;font-size:20px;">{heading}</h2>'
        f'<p style="margin:0 0 16px;color:#cbd5e1;">Hi <strong>{username}</strong>,</p>'
        f'<p style="margin:0 0 16px;color:#cbd5e1;">{intro}</p>'
        f'<div style="text-align:center;margin:20px 0;padding:16px;background:#1e293b;border-radius:10px;'
        f'letter-spacing:8px;font-size:28px;font-weight:700;color:#2dd4bf;">{otp}</div>'
        f'<p style="margin:0 0 8px;font-size:13px;color:#94a3b8;">This OTP is valid for 10 minutes.</p>'
        f'<p style="margin:0;font-size:13px;color:#94a3b8;">{ignore_note}</p>'
        f'</div>'
    )
    return _send_ses_email(to_email, subject, html_body, text_body)


def send_password_reset_otp_email(to_email: str, username: str, otp: str) -> bool:
    """Send a 6-digit password reset OTP email that expires in 10 minutes."""
    return _send_otp_email(
        to_email=to_email,
        username=username,
        otp=otp,
        subject="Your BLE Sense password reset OTP",
        heading="BLE Sense Password Reset",
        intro="Use the 6-digit verification code below to reset your password:",
        ignore_note="If you did not request a password reset, you can safely ignore this email.",
    )


def send_signup_otp_email(to_email: str, username: str, otp: str) -> bool:
    """Send a 6-digit signup verification OTP email before creating the user account."""
    return _send_otp_email(
        to_email=to_email,
        username=username,
        otp=otp,
        subject="Verify your BLE Sense account (OTP)",
        heading="Verify Your BLE Sense Email",
        intro="Use the 6-digit verification code below to finish creating your account:",
        ignore_note="If you did not try to create an account, you can safely ignore this email.",
    )

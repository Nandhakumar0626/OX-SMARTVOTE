import hashlib
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from flask import current_app
from app.extensions import db
from app.models import OtpVerification


def hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode("utf-8")).hexdigest()


def _send_email_smtp(to_email: str, otp_code: str, org_code: str) -> bool:
    """Send OTP via SMTP if configured; returns False if credentials are not set."""
    username = current_app.config.get("MAIL_USERNAME", "")
    password = current_app.config.get("MAIL_PASSWORD", "")
    if not username or not password:
        return False

    msg = EmailMessage()
    msg["Subject"] = f"OX SMARTVOTE Verification OTP ({org_code})"
    msg["From"] = username
    msg["To"] = to_email
    msg.set_content(
        f"Your OX SMARTVOTE one-time verification code is: {otp_code}\n\n"
        f"Organization: {org_code}\n"
        "This code expires in 5 minutes. Do not share it with anyone."
    )

    server = smtplib.SMTP(current_app.config["MAIL_SERVER"], current_app.config["MAIL_PORT"], timeout=10)
    try:
        server.starttls()
        server.login(username, password)
        server.send_message(msg)
        return True
    finally:
        server.quit()


def create_and_send_email_otp(organization_id: int, org_code: str, target_email: str) -> dict:
    """Generate 6-digit OTP, store hash in SQLite, and send via SMTP (or return demo fallback)."""
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    expiry_secs = current_app.config.get("OTP_EXPIRY_SECONDS", 300)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expiry_secs)

    # Invalidate previous unused OTPs for this email in the same org
    OtpVerification.query.filter_by(
        organization_id=organization_id, target_email=target_email, is_used=False
    ).update({"is_used": True})

    record = OtpVerification(
        organization_id=organization_id,
        target_email=target_email,
        otp_hash=hash_otp(otp_code),
        expires_at=expires_at,
        is_used=False,
    )
    db.session.add(record)
    db.session.commit()

    sent_real = False
    try:
        sent_real = _send_email_smtp(target_email, otp_code, org_code)
    except Exception:
        sent_real = False

    result = {
        "delivered_via": "smtp_email" if sent_real else "demo_fallback",
        "expires_in_seconds": expiry_secs,
    }
    if not sent_real:
        result["demo_otp"] = otp_code
    return result


def verify_email_otp(organization_id: int, target_email: str, otp_code: str) -> tuple[bool, str]:
    """Verify latest unused OTP record for email and org."""
    record = (
        OtpVerification.query.filter_by(
            organization_id=organization_id, target_email=target_email, is_used=False
        )
        .order_by(OtpVerification.id.desc())
        .first()
    )
    if not record:
        return False, "No active OTP found. Please request a new OTP."

    now = datetime.now(timezone.utc)
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if now > expires_at:
        record.is_used = True
        db.session.commit()
        return False, "OTP expired. Please request a new code."

    record.attempts += 1
    if record.attempts > 5:
        record.is_used = True
        db.session.commit()
        return False, "Too many wrong OTP attempts. Request a new OTP."

    if record.otp_hash != hash_otp(otp_code):
        db.session.commit()
        return False, "Invalid OTP code."

    record.is_used = True
    db.session.commit()
    return True, "Email OTP verified."
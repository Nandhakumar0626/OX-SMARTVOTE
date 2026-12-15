import hashlib
import json
import secrets
import smtplib
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from flask import current_app
from app.extensions import db
from app.models import OtpVerification


def hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode("utf-8")).hexdigest()


def _otp_body(otp_code: str, org_code: str) -> tuple[str, str]:
    subject = f"OX SMARTVOTE Verification OTP ({org_code})"
    body = (
        f"Your OX SMARTVOTE one-time verification code is: {otp_code}\n\n"
        f"Organization: {org_code}\n"
        "This code expires in 5 minutes. Do not share it with anyone."
    )
    return subject, body


def _send_email_brevo(to_email: str, otp_code: str, org_code: str) -> bool:
    """Send OTP over HTTPS port 443 via Brevo API (works on Render free tier)."""
    api_key = (current_app.config.get("BREVO_API_KEY") or "").strip()
    sender = (
        current_app.config.get("BREVO_SENDER_EMAIL")
        or current_app.config.get("MAIL_USERNAME")
        or ""
    ).strip()
    if not api_key or not sender:
        return False

    subject, body = _otp_body(otp_code, org_code)
    payload = json.dumps({
        "sender": {"name": "OX SMARTVOTE", "email": sender},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": body,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=payload,
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return 200 <= resp.status < 300


def _send_email_resend(to_email: str, otp_code: str, org_code: str) -> bool:
    """Send OTP over HTTPS port 443 via Resend API."""
    api_key = (current_app.config.get("RESEND_API_KEY") or "").strip()
    sender = (
        current_app.config.get("RESEND_FROM_EMAIL")
        or "OX SMARTVOTE <onboarding@resend.dev>"
    ).strip()
    if not api_key:
        return False

    subject, body = _otp_body(otp_code, org_code)
    payload = json.dumps({
        "from": sender,
        "to": [to_email],
        "subject": subject,
        "text": body,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return 200 <= resp.status < 300


def _send_email_smtp(to_email: str, otp_code: str, org_code: str) -> bool:
    """Send OTP via SMTP if configured; returns False if credentials are not set."""
    username = (current_app.config.get("MAIL_USERNAME") or "").strip()
    password = (current_app.config.get("MAIL_PASSWORD") or "").strip()
    if not username or not password:
        return False

    subject, body = _otp_body(otp_code, org_code)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = username
    msg["To"] = to_email
    msg.set_content(body)

    server = smtplib.SMTP(current_app.config["MAIL_SERVER"], current_app.config["MAIL_PORT"], timeout=6)
    try:
        server.starttls()
        server.login(username, password)
        server.send_message(msg)
        return True
    finally:
        server.quit()


def create_and_send_email_otp(organization_id: int, org_code: str, target_email: str) -> dict:
    """Generate 6-digit OTP, store hash in DB, and send via HTTPS API or SMTP (with demo fallback)."""
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    expiry_secs = current_app.config.get("OTP_EXPIRY_SECONDS", 300)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expiry_secs)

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

    delivered_via = "demo_fallback"
    for channel, sender_fn in (
        ("https_brevo", _send_email_brevo),
        ("https_resend", _send_email_resend),
        ("smtp_email", _send_email_smtp),
    ):
        try:
            if sender_fn(target_email, otp_code, org_code):
                delivered_via = channel
                break
        except Exception:
            continue

    result = {
        "delivered_via": delivered_via,
        "expires_in_seconds": expiry_secs,
    }
    if delivered_via == "demo_fallback":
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

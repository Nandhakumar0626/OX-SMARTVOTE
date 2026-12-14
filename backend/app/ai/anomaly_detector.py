from datetime import datetime, timedelta, timezone
import numpy as np
from app.extensions import db
from app.models import OfflineSyncLog, OtpVerification, SecurityAlert, Vote
from app.models.core_models import to_utc_iso


def _as_utc(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _create_alert_if_new(org_id, election_id, severity, alert_type, description, risk_score):
    exists = SecurityAlert.query.filter_by(
        organization_id=org_id,
        alert_type=alert_type,
        is_resolved=False,
    ).first()
    if exists:
        return None

    alert = SecurityAlert(
        organization_id=org_id,
        election_id=election_id,
        severity=severity,
        alert_type=alert_type,
        description=description[:250],
        risk_score=round(float(risk_score), 2),
        is_resolved=False,
    )
    db.session.add(alert)
    return alert


def scan_election_anomalies(organization_id: int, election_id: int = None) -> list[dict]:
    """
    Analyze OTP bursts, ballot velocity spikes (NumPy), and offline sync conflicts
    to detect suspicious election behavior without inspecting ballot choices.
    """
    now = datetime.now(timezone.utc)
    recent_cutoff = now - timedelta(minutes=10)

    # 1. Check recent OTP burst / repeated wrong attempts
    recent_otps = OtpVerification.query.filter_by(organization_id=organization_id).all()
    burst_count = sum(
        1 for o in recent_otps if _as_utc(o.created_at) and _as_utc(o.created_at) >= recent_cutoff
    )
    high_fail_otps = [o for o in recent_otps if o.attempts >= 3]

    if burst_count >= 5:
        score = min(0.99, 0.55 + (burst_count * 0.05))
        _create_alert_if_new(
            organization_id,
            election_id,
            "HIGH",
            "OTP_BURST_DETECTED",
            f"{burst_count} OTP requests detected in the last 10 minutes.",
            score,
        )

    if high_fail_otps:
        _create_alert_if_new(
            organization_id,
            election_id,
            "MEDIUM",
            "REPEATED_OTP_FAILURES",
            f"{len(high_fail_otps)} OTP verification sessions reached 3+ failed attempts.",
            0.72,
        )

    # 2. Check ballot casting velocity anomalies using NumPy time-interval std dev
    if election_id:
        votes = Vote.query.filter_by(election_id=election_id).order_by(Vote.cast_at.asc()).all()
        if len(votes) >= 5:
            timestamps = np.array([_as_utc(v.cast_at).timestamp() for v in votes], dtype=float)
            intervals = np.diff(timestamps)
            fast_bursts = int(np.sum(intervals < 1.5))
            if fast_bursts >= 3:
                _create_alert_if_new(
                    organization_id,
                    election_id,
                    "HIGH",
                    "BALLOT_VELOCITY_SPIKE",
                    f"Detected {fast_bursts} ballots cast under 1.5s apart (automated burst pattern).",
                    0.89,
                )

    # 3. Check offline sync conflicts
    conflicts = OfflineSyncLog.query.filter_by(
        organization_id=organization_id, status="CONFLICT"
    ).count()
    if conflicts > 0:
        _create_alert_if_new(
            organization_id,
            election_id,
            "MEDIUM",
            "OFFLINE_SYNC_CONFLICT",
            f"{conflicts} offline booth batch(es) reported duplicate-vote conflicts.",
            0.66,
        )

    db.session.commit()

    alerts = (
        SecurityAlert.query.filter_by(organization_id=organization_id)
        .order_by(SecurityAlert.id.desc())
        .all()
    )
    return [
        {
            "id": a.id,
            "severity": a.severity,
            "alert_type": a.alert_type,
            "description": a.description,
            "risk_score": a.risk_score,
            "is_resolved": a.is_resolved,
            "created_at": to_utc_iso(a.created_at),
        }
        for a in alerts
    ]
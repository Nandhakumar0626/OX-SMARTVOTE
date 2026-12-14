# OX SMARTVOTE (OX7) — User Guide

## 1. Running the Platform
1. Open terminal in `D:\OX PROJECT\backend`.
2. Run `& "D:\OX PROJECT\venv\Scripts\python.exe" run.py`.
3. Open `http://127.0.0.1:5000` in browser.

## 2. Default Demo Accounts (Password: `Pass@123`)
- Super Admin (`GLOBAL`): `OX-SUPER-01`
- Senior Admin (`GLOBAL`): `OX-SNR-01`
- Org Admin (`OX-DEMO-2026`): `OX-ORG-01`
- Election Officer (`OX-DEMO-2026`): `OX-EO-01`
- Independent Auditor (`OX-DEMO-2026`): `OX-AUD-01`

## 3. Voting Flows
1. Click **Vote Now** -> enter Org Code (`OX-DEMO-2026`) -> **Load Mode**.
2. **`EMAIL_OTP` Mode:** Enter voter email -> receive 6-digit OTP -> verify & cast encrypted ballot.
3. **`IRIS_BIOMETRIC` Mode:** Opens the Dual-Eye & Iris Biometric Kiosk (`face-liveness.html`). Align both eyes in webcam (or upload a photo fallback) -> verify 4x zoomed iris view -> click **Verify Iris & Unlock Ballot** -> cast vote via `POST /api/vote` -> click **Next Voter** for the next student. Repeat voters are blocked (`DUPLICATE DETECTED — Already voted`).
4. Save or verify your anonymous receipt (`OX7-RCPT-...`) in **Verify Receipt**.

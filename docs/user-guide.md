# OX SMARTVOTE (OX7) — User Guide

## 1. Running the Platform
1. Open terminal in `D:\OX PROJECT\backend`.
2. Run `& "D:\OX PROJECT\venv\Scripts\python.exe" run.py`.
3. Open `http://127.0.0.1:5000` in browser.

## 2. Organizer Registration, Login & Setup
1. Click **Admin Login** (`/login`).
2. Either **Create Account** with your own **Username + Password** (creates your private election workspace automatically) or **Sign In** with pre-seeded **Username:** `admin` | **Password:** `Admin@123`.
3. Configure Election Title, Status (`LIVE`), Verification Mode (`EMAIL_OTP` or `IRIS_BIOMETRIC`), Candidates (with optional Party & Photo), Iris Locks, Offline Sync, Integrity Audit, and click **Copy Voter Link** to share your private election URL (`?election_id=...`).

## 3. Voting Flows
1. Click **Vote Now** (`/vote`) or open the organizer's shareable Voter Link, and choose your election from **Select Active Election**.
2. **`EMAIL_OTP` Mode:** Enter voter email -> receive 6-digit OTP -> verify & cast encrypted ballot.
3. **`IRIS_BIOMETRIC` Mode:** Opens the Dual-Eye & Iris Biometric Kiosk (`/iris`). Align face straight and blink once (or upload a photo fallback) -> click **Verify Iris & Unlock Ballot** -> cast vote via `POST /api/vote` -> click **Next Voter** for the next student. Repeat voters are blocked (`DUPLICATE DETECTED — Already voted`).
4. Verify receipts in `/pages/receipts/receipt.html` and view live charts by election in `/pages/results/results.html`.

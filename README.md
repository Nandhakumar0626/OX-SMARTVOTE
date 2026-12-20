# OX SMARTVOTE (OX7)

**An Intelligent, Secure, Privacy-Preserving and Tamper-Evident E-Voting Platform**

## Key Highlights
- **Organizer Register & Login:** Any organizer can **Create Account** or **Sign In** with **Username + Password** (`admin` / `Admin@123` is pre-seeded) and immediately manage their own private, isolated election workspace (election settings, candidates/manifestos, iris vote locks, offline sync, and Integrity Center audit).
- **Passwordless Voter Verification (2 Active Modes):**
  1. `EMAIL_OTP` (6-digit Email OTP via Gmail SMTP locally or HTTPS Brevo/Resend API on Render)
  2. `IRIS_BIOMETRIC` (Normal-camera MediaPipe FaceMesh dual-iris tracking `468`/`473`, frontal pose gate, eye-blink liveness anti-spoof, 4x zoomed view with circular iris masking, cosine similarity `>= 0.65` duplicate detection & logging)
- **Anonymous Encrypted Voting:** Fernet encryption (`cryptography`) with strict separation between voter verification (`election_voters`, `voter_iris_records`) and anonymous ballots (`votes`, `vote_receipts`). Voters pick an election from the active list or open the organizer's shareable `?election_id=` link.
- **Integrity Center & AI Security:** Append-only SHA-256 hash-chained ledger, chronological activity replay, NumPy anomaly detection, duplicate biometric alert logging, and controlled offline booth sync.

## How to Run Locally
1. Run automated security & API tests (`D:\OX PROJECT\backend`):
   ```powershell
   & "D:\OX PROJECT\venv\Scripts\python.exe" -m pytest -v
   ```
2. Start the unified server (serves both Backend API & Frontend UI):
   ```powershell
   & "D:\OX PROJECT\venv\Scripts\python.exe" run.py
   ```
3. Open in browser: `http://127.0.0.1:5000`

## Pre-Seeded Organizer Login
- **Username:** `admin`
- **Password:** `Admin@123`
- Or click **Create Account** on `/login` (`/register`) to register a new organizer account with your own private election.

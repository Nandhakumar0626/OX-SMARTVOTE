# OX SMARTVOTE (OX7)

**An Intelligent, Secure, Privacy-Preserving and Tamper-Evident E-Voting Platform**

## Key Highlights
- **Multi-Organization Isolation:** Colleges, universities, clubs, and associations run in strictly isolated workspaces.
- **7-Role RBAC:** Super Admin, Senior Admin, Organization Admin, Election Officer, Candidate, Voter, Independent Auditor.
- **Admin-Selectable Voter Verification Modes:**
  1. `EMAIL_OTP` (Auto-generated 6-digit Email OTP via Gmail SMTP or demo fallback)
  2. `IRIS_BIOMETRIC` (Normal-camera MediaPipe FaceMesh dual-iris tracking `468`/`473`, 4x zoomed view, zero-mean unit-norm vector extraction, cosine similarity `>= 0.65` duplicate detection & logging)
- **Anonymous Encrypted Voting:** Fernet encryption (`cryptography`) with strict separation between voter verification (`election_voters`, `voter_iris_records`) and anonymous ballots (`votes`, `vote_receipts`).
- **Integrity Center & AI Security:** Append-only SHA-256 hash-chained ledger, chronological activity replay, NumPy anomaly detection, duplicate biometric alert logging, and controlled offline booth sync.

## How to Run Locally
1. Open terminal in `backend/` and activate virtual environment (`D:\OX PROJECT\venv`).
2. Run automated security & API tests:
   ```powershell
   & "D:\OX PROJECT\venv\Scripts\python.exe" -m pytest -v
   ```
3. Start the unified server (serves both Backend API & Frontend UI):
   ```powershell
   & "D:\OX PROJECT\venv\Scripts\python.exe" run.py
   ```
4. Open in browser: `http://127.0.0.1:5000`

## Seeded Demo Credentials (`OX-DEMO-2026`, Password: `Pass@123`)
- **Super Admin (`GLOBAL`):** `OX-SUPER-01`
- **Senior Admin (`GLOBAL`):** `OX-SNR-01`
- **Organization Admin:** `OX-ORG-01`
- **Election Officer:** `OX-EO-01`
- **Independent Auditor:** `OX-AUD-01`

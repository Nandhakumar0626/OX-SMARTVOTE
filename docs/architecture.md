# OX SMARTVOTE (OX7) — System Architecture

## Layers
1. **Presentation & Biometric Kiosk (`frontend/`):** Responsive Bootstrap 5 dashboards served directly by Flask on port `5000`, Chart.js analytics, and standard-camera MediaPipe FaceMesh (`refineLandmarks: true`) tracking eye contours and iris centers (`468`, `473`) with 4x zoomed side-by-side iris rendering.
2. **API & RBAC Layer (`backend/app/routes/`, `backend/app/security/rbac.py`):** JWT-authenticated REST APIs enforcing role permissions and `organization_id` tenant isolation.
3. **Verification Engine (`backend/app/verification/`):**
   - `otp_service.py`: Time-bound SHA-256 hashed Email OTP via Gmail SMTP (`smtplib`) with demo fallback.
   - `iris_service.py`: Zero-mean, unit-norm vector normalization and NumPy cosine similarity duplicate matching (`threshold = 0.65`) for `POST /api/verify-iris` & `POST /api/vote`.
4. **Ballot Cryptography & Ledger (`crypto_service.py`, `ledger_service.py`):** Fernet AES-128-CBC + HMAC-SHA256 encrypted ballots paired with SHA-256 append-only ledger blocks.
5. **Anomaly & Offline Sync (`ai/anomaly_detector.py`, `ai_offline_routes.py`):** Statistical spike flags, duplicate iris alerts, and conflict-blocking offline packet reconciliation.

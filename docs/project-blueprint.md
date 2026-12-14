# OX SMARTVOTE (OX7) — Project Blueprint

## 1. Problem Statement
Traditional and basic online voting systems suffer from manual booth overhead, lack of verifiable receipts, vulnerability to repeat/duplicate voting without pre-enrolled biometric databases, and risk of database tampering or administrator bias.

## 2. Solution Overview
OX SMARTVOTE (OX7) is a multi-organization, privacy-preserving, tamper-evident e-voting platform built with HTML5/Bootstrap 5/MediaPipe FaceMesh/Chart.js and Python Flask + SQLite + NumPy + Cryptography (Fernet).

## 3. Key Capabilities
- **2 Active Zero-Registration Voter Modes:** Admin chooses between `EMAIL_OTP` and `IRIS_BIOMETRIC` (MediaPipe FaceMesh dual-iris tracking landmarks `468` & `473` with 4x zoomed dual-iris viewer, upload fallback, and `Next Voter` kiosk reset).
- **Biometric Duplicate Vote Blocking:** Extracts a zero-mean, unit-norm grayscale vector and checks cosine similarity (`>= 0.65`) via `POST /api/verify-iris`; matches block the ballot with similarity percentage and original timestamp and log a high-severity alert.
- **Strict Ballot Anonymity:** `votes` and `vote_receipts` contain zero `voter_id` or `user_id` columns.
- **7-Role RBAC + Tenant Isolation:** Enforces strict separation between platform admins, org admins, election officers, candidates, voters, and independent auditors.
- **SHA-256 Tamper-Evident Ledger:** Chained hash blocks detect any unauthorized row tampering.

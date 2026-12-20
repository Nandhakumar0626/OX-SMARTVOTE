# OX SMARTVOTE (OX7) — Project Blueprint

## 1. Problem Statement
Traditional and basic online voting systems suffer from manual booth overhead, lack of verifiable receipts, vulnerability to repeat/duplicate voting without pre-enrolled biometric databases, and risk of database tampering or administrator bias.

## 2. Solution Overview
OX SMARTVOTE (OX7) is a single-system, privacy-preserving, tamper-evident e-voting platform built with HTML5/Bootstrap 5/MediaPipe FaceMesh/Chart.js and Python Flask + SQLite/PostgreSQL + NumPy + Cryptography (Fernet).

## 3. Key Capabilities
- **Single Admin Login:** One administrator signs in with username + password to manage elections, candidates, voter locks, offline sync, and integrity verification in one portal.
- **2 Passwordless Voter Modes:** `EMAIL_OTP` and `IRIS_BIOMETRIC` (MediaPipe FaceMesh dual-iris tracking landmarks `468` & `473`, frontal pose gate, blink liveness, 4x zoom circular iris crop, upload fallback, and `Next Voter` kiosk reset).
- **Biometric Duplicate Vote Blocking:** Cosine similarity (`>= 0.65`) via `POST /api/verify-iris` blocks repeat voters with similarity percentage and local timestamp and logs a high-severity alert.
- **Strict Ballot Anonymity:** `votes` and `vote_receipts` contain zero `voter_id` or `user_id` columns.
- **SHA-256 Tamper-Evident Ledger:** Chained hash blocks detect any unauthorized row tampering.

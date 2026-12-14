# OX SMARTVOTE (OX7) — Database Design

1. **Core Governance:** `roles`, `organizations`, `users`
2. **Election & Candidates:** `elections`, `candidates`, `manifestos`, `election_candidates`
3. **Voter Verification & Duplicate Prevention:** `voters`, `election_voters`, `voter_iris_records`, `otp_verifications`
4. **Anonymous Voting Box (No `voter_id`):** `votes`, `vote_receipts`
5. **Integrity, Audit & Offline Sync:** `ledger_entries`, `audit_logs`, `security_alerts`, `offline_sync_logs`

### Privacy Guarantee
When a ballot is cast, `election_voters.has_voted` flips to `1` (for Email OTP) or `voter_iris_records` stores the normalized dual-iris vector + `voted_at` (for Iris Biometric), without linking the voter or iris vector to the chosen candidate inside `votes.encrypted_ballot`.

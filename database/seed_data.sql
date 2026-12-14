-- ============================================================================
-- OX SMARTVOTE (OX7) - Seed Data Reference Script
-- ============================================================================

INSERT OR IGNORE INTO roles (id, name, description) VALUES
(1, 'super_admin', 'Platform owner managing all organizations'),
(2, 'senior_admin', 'Platform escalation and compliance oversight team'),
(3, 'organization_admin', 'Manages a single organization election and roster'),
(4, 'election_officer', 'Operates polling day status and offline booth sync'),
(5, 'candidate', 'Manages own profile and digital manifesto'),
(6, 'voter', 'Verified voter casting an encrypted anonymous ballot'),
(7, 'independent_auditor', 'Read-only observer verifying ledger and AI alerts');

INSERT OR IGNORE INTO organizations (id, code, name, org_type, status) VALUES
(1, 'OX-DEMO-2026', 'Demo College Student Council', 'College / University', 'ACTIVE');

INSERT OR IGNORE INTO elections (id, organization_id, title, description, status, verification_mode) VALUES
(1, 1, 'Student Council General Election 2026', 'Annual student leadership election with isolated org workspace.', 'LIVE', 'EMAIL_OTP');

INSERT OR IGNORE INTO candidates (id, organization_id, candidate_code, full_name, party, department) VALUES
(1, 1, 'CAND-101', 'Aarav Krish', 'Tech & Innovation Alliance', 'B.E. Computer Science (Final Year)'),
(2, 1, 'CAND-102', 'Divya Bharathi', 'Student Welfare Front', 'B.Tech IT (Final Year)'),
(3, 1, 'CAND-103', 'Sanjay Kumar', 'Green & Sports Movement', 'B.E. Mechanical (Final Year)');
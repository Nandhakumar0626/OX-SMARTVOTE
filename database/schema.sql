-- ============================================================================
-- OX SMARTVOTE (OX7) - Relational Database Schema (17 Tables)
-- Privacy-Preserving & Tamper-Evident E-Voting Architecture
-- ============================================================================

CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name VARCHAR(50) NOT NULL UNIQUE,
    description VARCHAR(200)
);

CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    org_type VARCHAR(80) NOT NULL DEFAULT 'College / University',
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NULL REFERENCES organizations(id),
    role_id INTEGER NOT NULL REFERENCES roles(id),
    unique_identifier VARCHAR(80) NOT NULL UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS elections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    title VARCHAR(180) NOT NULL,
    description TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'UPCOMING',
    verification_mode VARCHAR(40) NOT NULL DEFAULT 'EMAIL_OTP',
    start_time DATETIME,
    end_time DATETIME,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    user_id INTEGER NULL REFERENCES users(id),
    candidate_code VARCHAR(40) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    party VARCHAR(120) NOT NULL DEFAULT 'Independent',
    department VARCHAR(120) NOT NULL DEFAULT 'Student Representative',
    photo_data TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (organization_id, candidate_code)
);

CREATE TABLE IF NOT EXISTS manifestos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER NOT NULL UNIQUE REFERENCES candidates(id),
    slogan VARCHAR(250) NOT NULL,
    bio TEXT,
    promises_json TEXT NOT NULL DEFAULT '[]',
    compare_json TEXT NOT NULL DEFAULT '{}',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS election_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER NOT NULL REFERENCES elections(id),
    candidate_id INTEGER NOT NULL REFERENCES candidates(id),
    UNIQUE (election_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS voters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    voter_identifier VARCHAR(120) NOT NULL,
    full_name VARCHAR(120),
    email VARCHAR(150),
    is_eligible BOOLEAN NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (organization_id, voter_identifier)
);

CREATE TABLE IF NOT EXISTS election_voters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER NOT NULL REFERENCES elections(id),
    voter_id INTEGER NOT NULL REFERENCES voters(id),
    has_voted BOOLEAN NOT NULL DEFAULT 0,
    voted_at DATETIME,
    access_token_hash VARCHAR(128),
    qr_pass_code VARCHAR(80),
    UNIQUE (election_id, voter_id)
);

CREATE TABLE IF NOT EXISTS voter_iris_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    election_id INTEGER NOT NULL REFERENCES elections(id),
    iris_token_id VARCHAR(64) UNIQUE,
    iris_vector_json TEXT NOT NULL,
    voted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS otp_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    target_email VARCHAR(150) NOT NULL,
    otp_hash VARCHAR(128) NOT NULL,
    expires_at DATETIME NOT NULL,
    is_used BOOLEAN NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- STRICT ANONYMITY: Zero voter_id or user_id column on votes & vote_receipts
CREATE TABLE IF NOT EXISTS votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER NOT NULL REFERENCES elections(id),
    encrypted_ballot TEXT NOT NULL,
    ballot_hash VARCHAR(64) NOT NULL UNIQUE,
    cast_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS vote_receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER NOT NULL REFERENCES elections(id),
    receipt_code VARCHAR(40) NOT NULL UNIQUE,
    ballot_hash VARCHAR(64) NOT NULL,
    issued_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NULL REFERENCES organizations(id),
    election_id INTEGER NULL REFERENCES elections(id),
    block_index INTEGER NOT NULL,
    event_type VARCHAR(60) NOT NULL,
    event_summary VARCHAR(255) NOT NULL,
    prev_hash VARCHAR(64) NOT NULL,
    entry_hash VARCHAR(64) NOT NULL UNIQUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NULL REFERENCES organizations(id),
    actor_user_id INTEGER NULL REFERENCES users(id),
    actor_role VARCHAR(40) NOT NULL,
    action VARCHAR(100) NOT NULL,
    details VARCHAR(255),
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS security_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NULL REFERENCES organizations(id),
    election_id INTEGER NULL REFERENCES elections(id),
    severity VARCHAR(20) NOT NULL DEFAULT 'MEDIUM',
    alert_type VARCHAR(80) NOT NULL,
    description VARCHAR(255) NOT NULL,
    risk_score REAL NOT NULL DEFAULT 0.5,
    is_resolved BOOLEAN NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS offline_sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    election_id INTEGER NOT NULL REFERENCES elections(id),
    batch_code VARCHAR(40) NOT NULL UNIQUE,
    booth_name VARCHAR(120) NOT NULL,
    packet_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    conflict_notes VARCHAR(255),
    synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
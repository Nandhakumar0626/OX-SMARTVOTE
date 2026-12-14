import hashlib
from app.extensions import db
from app.models import LedgerEntry
from app.models.core_models import to_utc_iso


def _compute_entry_hash(block_index: int, event_type: str, summary: str, prev_hash: str) -> str:
    payload = f"{block_index}|{event_type}|{summary}|{prev_hash}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append_ledger_entry(organization_id, election_id, event_type: str, summary: str) -> LedgerEntry:
    """Append a new SHA-256 hash-chained entry to the tamper-evident ledger."""
    last = LedgerEntry.query.order_by(LedgerEntry.block_index.desc(), LedgerEntry.id.desc()).first()
    next_index = (last.block_index + 1) if last else 1
    prev_hash = last.entry_hash if last else ("0" * 64)

    clean_summary = summary[:250]
    entry_hash = _compute_entry_hash(next_index, event_type, clean_summary, prev_hash)

    entry = LedgerEntry(
        organization_id=organization_id,
        election_id=election_id,
        block_index=next_index,
        event_type=event_type,
        event_summary=clean_summary,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.session.add(entry)
    return entry


def verify_ledger_chain(organization_id=None) -> dict:
    """Walk the entire append-only chain and flag any tampered or broken blocks."""
    all_entries = LedgerEntry.query.order_by(LedgerEntry.block_index.asc(), LedgerEntry.id.asc()).all()
    expected_prev = "0" * 64
    intact = True
    broken_blocks = []
    serialized = []

    for entry in all_entries:
        recomputed = _compute_entry_hash(
            entry.block_index, entry.event_type, entry.event_summary, entry.prev_hash
        )
        is_valid = (entry.prev_hash == expected_prev) and (entry.entry_hash == recomputed)
        if not is_valid:
            intact = False
            broken_blocks.append(entry.block_index)
        expected_prev = entry.entry_hash

        if organization_id is None or entry.organization_id == organization_id:
            serialized.append({
                "index": entry.block_index,
                "event_type": entry.event_type,
                "summary": entry.event_summary,
                "prev_hash": entry.prev_hash,
                "entry_hash": entry.entry_hash,
                "is_valid": is_valid,
                "created_at": to_utc_iso(entry.created_at),
            })

    return {
        "intact": intact,
        "total_blocks": len(serialized),
        "broken_blocks": broken_blocks,
        "entries": serialized,
    }
import json
import numpy as np
from app.models import VoterIrisRecord
from app.models.core_models import to_utc_iso


def normalize_iris_vector(raw_vector) -> list[float]:
    """
    Validate and lighting-normalize (zero-mean, unit-norm) an iris feature vector.
    Raises ValueError if the input is empty, invalid, or completely flat.
    """
    if not isinstance(raw_vector, (list, tuple)) or len(raw_vector) < 16:
        raise ValueError("Valid iris feature vector (min 16 dimensions) is required.")

    try:
        vec = np.asarray(raw_vector, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError("Iris feature vector must contain numeric values.") from exc

    if vec.ndim != 1 or not np.all(np.isfinite(vec)):
        raise ValueError("Iris feature vector must be a 1D list of finite numbers.")

    centered = vec - float(np.mean(vec))
    norm = float(np.linalg.norm(centered))
    if norm < 1e-8:
        raise ValueError("Iris capture is flat or blank. Please retry camera or upload a clear photo.")

    unit_vec = centered / norm
    return [round(float(x), 6) for x in unit_vec]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two feature vectors."""
    a = np.asarray(vec_a, dtype=np.float64)
    b = np.asarray(vec_b, dtype=np.float64)
    if a.shape != b.shape or a.size == 0:
        return 0.0

    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-12:
        return 0.0
    score = float(np.dot(a, b) / denom)
    return max(-1.0, min(1.0, score))


def find_duplicate_iris(
    election_id: int,
    incoming_vector: list[float],
    threshold: float = 0.65,
    biometric_type: str = "IRIS",
) -> dict | None:
    """
    Compare incoming normalized biometric vector against saved vectors of the same biometric_type
    (IRIS or FACE) for an election. Returns match metadata if cosine similarity >= threshold.
    """
    records = (
        VoterIrisRecord.query.filter_by(election_id=election_id, biometric_type=biometric_type)
        .order_by(VoterIrisRecord.id.asc())
        .all()
    )

    best_match = None
    best_score = -1.0

    for rec in records:
        try:
            saved_vec = json.loads(rec.iris_vector_json)
        except (TypeError, ValueError):
            continue

        score = cosine_similarity(incoming_vector, saved_vec)
        if score >= threshold and score > best_score:
            best_score = score
            best_match = {
                "record_id": rec.id,
                "similarity": round(score, 4),
                "similarity_percent": round(score * 100.0, 1),
                "original_vote_timestamp": to_utc_iso(rec.voted_at),
            }

    return best_match

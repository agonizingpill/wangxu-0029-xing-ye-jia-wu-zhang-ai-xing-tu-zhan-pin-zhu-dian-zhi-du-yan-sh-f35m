"""Score tactile rhythm and drift using robust scaling and PCA reconstruction."""
import numpy as np
from sklearn.decomposition import PCA
from sklearn.preprocessing import RobustScaler

from core.errors import DomainError
from domain.calibration import FEATURES


def summarize(contacts):
    dwell = [touch["dwell_ms"] for touch in contacts]
    return [
        float(np.median(dwell)),
        float(np.quantile([touch["drift_mm"] for touch in contacts], .90)),
        float(np.mean([touch["retries"] for touch in contacts])),
        max(dwell) - min(dwell),
    ]


def diagnostics(model, scale, raw, projected):
    reconstruction = model.inverse_transform(projected)
    drift = np.linalg.norm(raw - reconstruction, axis=1)
    radius = np.linalg.norm(projected / scale, axis=1)
    return drift, radius


def fit(references):
    source = np.array([[row[key] for key in FEATURES] for row in references])
    scaler = RobustScaler().fit(source)
    normalized = scaler.transform(source)
    if np.linalg.matrix_rank(normalized) < 2:
        raise DomainError(409, "Reference traces need independent tactile variation")
    model = PCA(n_components=2, svd_solver="full").fit(normalized)
    scale = np.maximum(np.sqrt(model.explained_variance_), .05)
    mapped = model.transform(normalized)
    errors, radii = diagnostics(model, scale, normalized, mapped)
    limits = [max(float(np.quantile(values, .95) * 1.25), .35) for values in (errors, radii)]
    return {"scaler": scaler, "model": model, "scale": scale, "limits": limits,
            "explained_variance": model.explained_variance_ratio_.tolist()}


def score_trace(bundle, contacts):
    current = bundle["scaler"].transform([summarize(contacts)])
    projection = bundle["model"].transform(current)
    errors, radii = diagnostics(bundle["model"], bundle["scale"], current, projection)
    error, radius = float(errors[0]), float(radii[0])
    limits = bundle["limits"]
    return {"coordinates": projection[0].tolist(), "error": error, "radius": radius, "limits": limits,
            "explained_variance": bundle["explained_variance"],
            "within_reference": error <= limits[0] and radius <= limits[1]}


def measure(contacts, references):
    return score_trace(fit(references), contacts)

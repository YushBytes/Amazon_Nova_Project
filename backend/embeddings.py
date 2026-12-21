"""Local semantic embeddings for guideline retrieval (ADR 0019).

WHAT THIS IS
------------
A text embedding model that runs on this host: BAAI/bge-small-en-v1.5 (MIT),
in the quantized ONNX build Qdrant publishes, executed by fastembed on
onnxruntime. 384 dimensions, English, 512-token input window. No paid
service, no API key, and no guideline text leaves the machine.

SUPPLY CHAIN
------------
The model is fetched from the Hugging Face Hub at a PINNED commit, and every
file is checked against the SHA-256 recorded below before onnxruntime opens
it. A changed, truncated or substituted file is refused (fail closed) - the
deployment then serves keyword retrieval only and says so. Set
EMBEDDING_MODEL_DIR to a directory that already holds the files (the Docker
image bakes them in at build time) and nothing is downloaded at run time.

WHAT IT IS NOT
--------------
Similarity is not truth. A high cosine score means two texts are about the
same thing, not that a passage permits or forbids anything. Scores are not
calibrated probabilities and are never shown as percentages.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

PROVIDER_NONE = "none"
PROVIDER_LOCAL = "local"

MODEL_NAME = "BAAI/bge-small-en-v1.5"
MODEL_REPO = "Qdrant/bge-small-en-v1.5-onnx-Q"
MODEL_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
# Recorded on every embedded chunk. Vectors from different models are not
# comparable, so a chunk is scored semantically only against a query embedded
# by the SAME model id.
MODEL_ID = f"{MODEL_NAME}@{MODEL_REVISION[:7]}"
DIMENSIONS = 384
MODEL_FILES = {
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
}
BATCH_SIZE = 32


class EmbeddingUnavailable(RuntimeError):
    """The model cannot be used. The message is safe to show an operator."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_model_dir(directory: Path) -> Path:
    """Return `directory` if every pinned file is present with its exact hash."""
    for name, expected in MODEL_FILES.items():
        path = directory / name
        if not path.is_file():
            raise EmbeddingUnavailable(f"The embedding model file {name} is missing.")
        if _sha256(path) != expected:
            raise EmbeddingUnavailable(
                f"The embedding model file {name} does not match its pinned checksum."
            )
    return directory


def fetch_model(cache_dir: str | None = None) -> Path:
    """Download the pinned revision (or reuse the cache) and verify it."""
    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(
            repo_id=MODEL_REPO, revision=MODEL_REVISION,
            allow_patterns=sorted(MODEL_FILES), cache_dir=cache_dir,
        )
    except Exception as exc:  # network, permissions, hub outage
        raise EmbeddingUnavailable("The embedding model could not be downloaded.") from exc
    return verify_model_dir(Path(path))


def model_dir() -> Path:
    import config

    configured = config.load_embedding_model_dir()
    if configured:
        return verify_model_dir(Path(configured))
    return fetch_model(config.load_embedding_cache_dir())


_lock = threading.Lock()
_model = None
_failure: str | None = None


def enabled() -> bool:
    import config

    return config.load_embedding_provider() == PROVIDER_LOCAL


def _load():
    """The process-wide model, loaded once. A failure is remembered, not retried
    per request, so a broken model costs one log line instead of one per search."""
    global _model, _failure
    if _model is not None:
        return _model
    if _failure is not None:
        raise EmbeddingUnavailable(_failure)
    with _lock:
        if _model is not None:
            return _model
        try:
            from fastembed import TextEmbedding

            directory = model_dir()
            _model = TextEmbedding(MODEL_NAME, specific_model_path=str(directory))
            logger.info("Embedding model %s loaded", MODEL_ID)
            return _model
        except EmbeddingUnavailable as exc:
            _failure = str(exc)
        except Exception:
            logger.exception("Embedding model failed to load")
            _failure = "The embedding model could not be loaded."
        logger.warning("Semantic retrieval unavailable: %s", _failure)
        raise EmbeddingUnavailable(_failure)


def reset() -> None:
    """Forget the loaded model and any remembered failure. For tests."""
    global _model, _failure
    _model = None
    _failure = None


def embed_passages(texts: list[str]) -> list[bytes]:
    """Unit-length float32 vectors for passages, packed as bytes (1.5 KB each)."""
    import numpy as np

    if not texts:
        return []
    vectors = _load().embed(list(texts), batch_size=BATCH_SIZE)
    return [np.asarray(v, dtype="<f4").tobytes() for v in vectors]


def embed_query(text: str) -> bytes:
    import numpy as np

    vector = next(iter(_load().query_embed([text])))
    return np.asarray(vector, dtype="<f4").tobytes()


def similarities(query: bytes, vectors: list[bytes]) -> list[float]:
    """Cosine similarity of `query` with each vector (all are unit length)."""
    import numpy as np

    if not vectors:
        return []
    q = np.frombuffer(query, dtype="<f4")
    matrix = np.frombuffer(b"".join(vectors), dtype="<f4").reshape(len(vectors), q.shape[0])
    return [float(s) for s in matrix @ q]


def status() -> dict:
    """A safe description for an API response: no path, no URL."""
    if not enabled():
        return {"provider": PROVIDER_NONE, "model": None, "available": False,
                "reason": "Semantic retrieval is not enabled on this deployment."}
    try:
        _load()
    except EmbeddingUnavailable as exc:
        return {"provider": PROVIDER_LOCAL, "model": MODEL_ID, "available": False,
                "reason": str(exc)}
    return {"provider": PROVIDER_LOCAL, "model": MODEL_ID, "available": True, "reason": None}


__all__ = (
    "DIMENSIONS", "EmbeddingUnavailable", "MODEL_FILES", "MODEL_ID", "MODEL_NAME",
    "MODEL_REPO", "MODEL_REVISION", "PROVIDER_LOCAL", "PROVIDER_NONE", "embed_passages",
    "embed_query", "enabled", "fetch_model", "model_dir", "reset", "similarities", "status",
    "verify_model_dir",
)

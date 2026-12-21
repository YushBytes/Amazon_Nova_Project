# NovaFlow backend image: the API (default command) and the worker
# (`python worker.py`) run from this same image (upgrade Phase 12, ADR 0018).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# FFmpeg/ffprobe are runtime prerequisites of extraction and reconstruction.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

# The exact, hash-checked runtime set (ADR 0004).
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

# The local embedding model (ADR 0019), fetched at its pinned revision and
# SHA-256-verified at BUILD time, so the running container never downloads
# anything: HF_HUB_OFFLINE makes a missing or altered model fail closed
# (keyword retrieval only) instead of reaching the network.
# The transcription model (ADR 0020) is fetched and verified the same way; the
# OCR models ship inside the hash-locked rapidocr wheel.
# Optional seed (ADR 0023 notes): the `hfseed` build context may point at a
# host Hugging Face hub cache so the pinned repos are not downloaded again.
# Seeded files are trusted only after the same SHA-256 verification.
COPY embeddings.py media_text.py ./
RUN --mount=type=bind,from=hfseed,target=/seed \
    mkdir -p /opt/hf-cache \
    && for repo in models--Qdrant--bge-small-en-v1.5-onnx-Q models--Systran--faster-whisper-base.en; do \
         if [ -d "/seed/$repo" ]; then cp -rL "/seed/$repo" /opt/hf-cache/; fi; done \
    && python -c "import embeddings, media_text; embeddings.fetch_model('/opt/hf-cache'); media_text.fetch_asr_model('/opt/hf-cache')" \
    && chmod -R a+rX /opt/hf-cache
ENV EMBEDDING_CACHE_DIR=/opt/hf-cache \
    TRANSCRIPTION_CACHE_DIR=/opt/hf-cache \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1

# Application code only: tests, caches and local data are excluded by
# .dockerignore. No secret is ever copied or baked in; configuration comes from
# the environment at run time.
COPY . .

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 novaflow && chown -R novaflow /app
USER novaflow

EXPOSE 8000

# Liveness touches no dependency (see app.py), so this checks the process only.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health/live || exit 1

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

"""Shared test configuration for the NovaFlow backend.

Three things happen here:

1. The backend directory is placed on ``sys.path`` so tests can import the
   application modules by their flat names (``import analyzer``), which is how
   the application itself imports them at runtime.

2. Dummy AWS/Mongo environment variables and a synthetic JWT signing key are
   set *before* any backend module is imported. Several backend modules build
   boto3 clients at module scope (``analyzer.py``, ``projects.py``,
   ``extractor.py``) and ``app.py`` resolves security settings at import time,
   so the environment has to look plausible. Client construction performs no
   network I/O, and every test patches the client objects, so no real AWS call
   is ever made. The values below are obvious non-secrets used only to stop
   botocore from searching the developer's real credential chain and to give
   the token tests a deterministic key.

3. An in-memory MongoDB substitute is provided, so authentication, signup,
   and video-ownership behaviour can be tested without a running database.
"""

import base64
import importlib
import io
import os
import struct
import sys
import zlib
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Deterministic, non-secret test configuration. Set before backend imports.
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_SESSION_TOKEN", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("S3_BUCKET_NAME", "test-bucket")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "TestFrames")
os.environ.setdefault("MONGODB_URL", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "novaflow_test")

# Synthetic signing key for the test process only. Long enough to satisfy the
# production validator and not present in config.KNOWN_INSECURE_SECRETS, so the
# token tests exercise the real validation path.
os.environ.setdefault(
    "JWT_SECRET_KEY", "pytest-only-synthetic-signing-key-0123456789abcdef"
)
os.environ.setdefault("NOVAFLOW_ENV", "development")
# Keyword retrieval unless a test opts in: the real-model tests
# (test_embeddings_model.py) enable it explicitly, so no other test downloads
# or loads the embedding model.
os.environ.setdefault("EMBEDDING_PROVIDER", "none")
# Likewise OCR and transcription (ADR 0020): the real-engine tests in
# test_media_text.py opt in.
os.environ.setdefault("OCR_PROVIDER", "none")
os.environ.setdefault("TRANSCRIPTION_PROVIDER", "none")
# ADR 0022: the model planner needs a local LLM; workflow tests default to the
# rule planner and the model planner is tested with a scripted model.
os.environ.setdefault("AGENT_PLANNER", "rules")

import pytest  # noqa: E402  (import after sys.path/env setup, intentionally)


# ---------------------------------------------------------------------------
# Rate limiter isolation
# ---------------------------------------------------------------------------

def _find_rate_limiter(application):
    """Locate the live RateLimitMiddleware instance in an app's stack."""
    from rate_limit import RateLimitMiddleware

    if getattr(application, "middleware_stack", None) is None:
        # Starlette builds this on first request; build it now so the
        # instance exists and can be reset before the test runs.
        application.middleware_stack = application.build_middleware_stack()

    node = application.middleware_stack
    while node is not None:
        if isinstance(node, RateLimitMiddleware):
            return node
        node = getattr(node, "app", None)
    return None


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Give every test a fresh rate-limit budget.

    The limiter is real in tests (it is a security control, so disabling it
    would hide regressions), but its counters live for the life of the
    process. Without this reset, a test that logs in repeatedly would throttle
    whichever test happened to run next.
    """
    import app as app_module

    limiter = _find_rate_limiter(app_module.app)
    if limiter is not None:
        limiter.reset()
    yield
    if limiter is not None:
        limiter.reset()


# ---------------------------------------------------------------------------
# In-memory S3 (Phase 4.1)
# ---------------------------------------------------------------------------

class FakeS3Error(Exception):
    """Base for the induced failures the source-store tests need."""


def _client_error(code, operation):
    """Build a real botocore ClientError so production handlers are exercised.

    Constructing the genuine exception type matters: `source_store` branches on
    `exc.response["Error"]["Code"]`, and a stand-in would let that branch rot.
    """
    from botocore.exceptions import ClientError

    return ClientError(
        {"Error": {"Code": code, "Message": "induced by a test"}}, operation
    )


class FakeS3:
    """Minimal in-memory S3 covering the operations the backend performs.

    Objects are bytes in a dict keyed by (bucket, key). Range reads are
    honoured because the playback route forwards Range to S3 and returns 206
    from the response, and a fake that ignored ranges would make that
    untestable.

    Failures are induced by setting `fail_put`, `fail_get`, or `fail_delete`
    to a botocore error code, or to a BotoCoreError subclass for a transport
    failure.
    """

    def __init__(self):
        self.objects = {}
        self.puts = []
        self.gets = []
        self.deletes = []
        self.fail_put = None
        self.fail_get = None
        self.fail_delete = None

    # -- helpers for tests --------------------------------------------------

    def seed(self, bucket, key, data):
        self.objects[(bucket, key)] = bytes(data)

    def has(self, bucket, key):
        return (bucket, key) in self.objects

    def keys(self):
        return sorted(key for _, key in self.objects)

    # -- the boto3 surface --------------------------------------------------

    def _maybe_fail(self, setting, operation):
        if setting is None:
            return
        if isinstance(setting, type) and issubclass(setting, Exception):
            raise setting()
        if isinstance(setting, Exception):
            raise setting
        raise _client_error(setting, operation)

    def put_object(self, Bucket, Key, Body=None, **kwargs):
        self._maybe_fail(self.fail_put, "PutObject")
        data = Body.read() if hasattr(Body, "read") else (Body or b"")
        self.objects[(Bucket, Key)] = bytes(data)
        self._bump_version(Bucket, Key)
        self.puts.append({"Bucket": Bucket, "Key": Key, **kwargs})
        # What S3 returns for a versioned bucket: the object's real ETag and
        # its new VersionId (a placeholder ETag made pinned reads fail).
        return {"ETag": self.etag(Bucket, Key), "VersionId": self._versions[(Bucket, Key)]}

    def get_object(self, Bucket, Key, Range=None, **kwargs):
        self._maybe_fail(self.fail_get, "GetObject")
        self.gets.append({"Bucket": Bucket, "Key": Key, "Range": Range, **kwargs})
        if (Bucket, Key) not in self.objects:
            raise _client_error("NoSuchKey", "GetObject")
        if kwargs.get("IfMatch") is not None and kwargs["IfMatch"] != self.etag(Bucket, Key):
            raise _client_error("PreconditionFailed", "GetObject")

        data = self.objects[(Bucket, Key)]
        if kwargs.get("VersionId") is not None:
            snapshot = getattr(self, "_history", {}).get((Bucket, Key, kwargs["VersionId"]))
            if snapshot is None:
                raise _client_error("NoSuchVersion", "GetObject")
            data = snapshot
        total = len(data)
        result = {}

        if Range:
            start, _, end = Range.partition("=")[2].partition("-")
            first = int(start) if start else 0
            last = int(end) if end else total - 1
            if first >= total or first > last:
                raise _client_error("InvalidRange", "GetObject")
            last = min(last, total - 1)
            data = data[first : last + 1]
            result["ContentRange"] = f"bytes {first}-{last}/{total}"

        result["Body"] = io.BytesIO(data)
        result["ContentLength"] = len(data)
        return result

    def delete_object(self, Bucket, Key, **kwargs):
        self._maybe_fail(self.fail_delete, "DeleteObject")
        self.deletes.append({"Bucket": Bucket, "Key": Key})
        self.objects.pop((Bucket, Key), None)
        return {}

    # -- upgrade Phase 3: direct uploads and finalized identities ------------
    #
    # ETags are the MD5 of the content, quoted, which is what S3 returns for a
    # single-part object under SSE-S3. Every write also records a version id,
    # as a versioned bucket would. `ignore_conditions = True` makes copy
    # ignore CopySourceIfMatch, reproducing the measured Moto behaviour, so a
    # test can prove the API's own read-back check catches a replacement.

    ignore_conditions = False
    fail_head = None
    fail_copy = None

    def etag(self, bucket, key):
        import hashlib

        return '"%s"' % hashlib.md5(self.objects[(bucket, key)]).hexdigest()

    def head_object(self, Bucket, Key, **kwargs):
        self._maybe_fail(self.fail_head, "HeadObject")
        if (Bucket, Key) not in self.objects:
            raise _client_error("404", "HeadObject")
        return {
            "ETag": self.etag(Bucket, Key),
            "ContentLength": len(self.objects[(Bucket, Key)]),
            "VersionId": self._versions.get((Bucket, Key)) if hasattr(self, "_versions") else None,
        }

    def _bump_version(self, bucket, key):
        if not hasattr(self, "_versions"):
            self._versions = {}
        self._version_counter = getattr(self, "_version_counter", 0) + 1
        self._versions[(bucket, key)] = f"v{self._version_counter}"
        if not hasattr(self, "_history"):
            self._history = {}
        self._history[(bucket, key, self._versions[(bucket, key)])] = self.objects[(bucket, key)]

    def copy_object(self, Bucket, Key, CopySource, CopySourceIfMatch=None, **kwargs):
        self._maybe_fail(self.fail_copy, "CopyObject")
        source = (CopySource["Bucket"], CopySource["Key"])
        if source not in self.objects:
            raise _client_error("NoSuchKey", "CopyObject")
        if (
            CopySourceIfMatch is not None
            and not self.ignore_conditions
            and self.etag(*source) != CopySourceIfMatch
        ):
            raise _client_error("PreconditionFailed", "CopyObject")
        if (
            kwargs.get("IfNoneMatch") == "*"
            and not self.ignore_conditions
            and (Bucket, Key) in self.objects
        ):
            raise _client_error("PreconditionFailed", "CopyObject")
        self.objects[(Bucket, Key)] = self.objects[source]
        self._bump_version(Bucket, Key)
        self.copies = getattr(self, "copies", []) + [{"from": source, "to": (Bucket, Key)}]
        return {"CopyObjectResult": {"ETag": self.etag(Bucket, Key)},
                "VersionId": self._versions[(Bucket, Key)]}

    def generate_presigned_post(self, Bucket, Key, Fields=None, Conditions=None, ExpiresIn=3600):
        self.presigned = getattr(self, "presigned", []) + [
            {"Bucket": Bucket, "Key": Key, "Fields": Fields, "Conditions": Conditions,
             "ExpiresIn": ExpiresIn}
        ]
        return {
            "url": f"https://{Bucket}.s3.test.invalid/",
            "fields": {**(Fields or {}), "key": Key, "policy": "test-policy",
                       "x-amz-signature": "test-signature"},
        }

    def browser_post(self, presigned, data):
        """What a browser POST to a presigned policy does to this fake."""
        bucket = presigned["url"].split("//", 1)[1].split(".", 1)[0]
        self.objects[(bucket, presigned["fields"]["key"])] = bytes(data)
        self._bump_version(bucket, presigned["fields"]["key"])


@pytest.fixture(autouse=True)
def _reset_aws_client_memo():
    """Drop aws_clients' memoized clients around every test.

    Phase 6 made clients process-wide and memoized. Without this, a test that
    injects a fake through `aws_clients.get_client` could leak it into the next
    test, or a real client built before a patch took effect could be reused
    afterwards - either way the test would pass or fail for the wrong reason.
    """
    import aws_clients

    aws_clients.reset()
    yield
    aws_clients.reset()


@pytest.fixture(autouse=True)
def fake_s3(monkeypatch):
    """Give every test an in-memory S3 for source-video storage.

    Autouse deliberately: `upload_source` is now on the upload path, so
    without this a test that uploads would attempt a real network call. Being
    autouse means no test in this suite can reach S3 by accident, which is a
    safety property as much as a convenience.

    Returns the FakeS3 so a test can seed objects, induce failures, or assert
    on the keys that were written.
    """
    import source_store

    store = FakeS3()
    monkeypatch.setattr(source_store, "_client", store)

    # Upgrade Phase 3: every S3 call in the application goes through
    # `source_store.s3_client()` (the pipeline, finalization, frames and
    # playback). The module-scope clients that `analyzer`, `extractor` and
    # `video_stitcher` used to bind - and that once let the suite reach real
    # AWS (Phase 9.1) - no longer exist. `aws_clients.get_client` is also
    # pointed at the fake, so any future direct use stays in memory.
    import aws_clients

    real_get_client = aws_clients.get_client

    def _get_client(service):
        return store if service == "s3" else real_get_client(service)

    monkeypatch.setattr(aws_clients, "get_client", _get_client)

    yield store
    monkeypatch.setattr(source_store, "_client", None, raising=False)


# ---------------------------------------------------------------------------
# Frames / analyzer fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def frame_jpeg_bytes() -> bytes:
    """A minimal JPEG-shaped byte string.

    The analyzer never decodes the image itself; it forwards the bytes to
    Bedrock (mocked in tests). Only the SOI/EOI markers matter for realism.
    """
    return b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"


# ---------------------------------------------------------------------------
# Replacement-image fixtures
# ---------------------------------------------------------------------------

def real_png(width: int = 16, height: int = 16, rgb=(220, 40, 40)) -> bytes:
    """A genuinely decodable PNG, built with the standard library alone.

    Phase 9.1. Until now every test that attached a replacement image used
    ``b"\\x89PNG\\r\\n\\x1a\\n" + b"\\x00" * N`` - the PNG magic number followed
    by padding. That is not an image: nothing can decode it. It satisfied the
    old validation, which only sniffed the first eight bytes, so the whole
    remediation workflow was exercised with a file that could never have been
    reconstructed from.

    Worse, that exact shape is the payload that makes FFmpeg **block** when it
    is given as a ``-loop 1`` overlay input, so the fixture was the hang. The
    asset layer now probes for decodability and rejects it, which is correct -
    and which is why a valid-path test needs a real image here.

    Deliberately stdlib-only (``zlib`` + ``struct``): no Pillow, no committed
    binary fixture, and no dependency on FFmpeg being installed to *build* the
    bytes. 16x16 clears ``remediation_assets.MIN_ASSET_PIXELS`` and the whole
    file is ~79 bytes.
    """
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    # 8-bit truecolour (colour type 2), no interlacing.
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    # Each scanline is a filter byte (0 = None) followed by RGB triples.
    raw = (b"\x00" + bytes(rgb) * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


# A real 16x16 baseline JPEG, 224 bytes, produced once with
#   ffmpeg -f lavfi -i color=c=red:size=16x16 -frames:v 1 -q:v 31 real.jpg
# and embedded so the fixture needs neither FFmpeg nor Pillow at test time.
# A JPEG cannot be hand-assembled from zlib the way a PNG can - it needs
# quantisation and Huffman tables - so this is a literal rather than a builder.
_REAL_JPEG_B64 = (
    "/9j/4AAQSkZJRgABAgAAAQABAAD//gAPTGF2YzYzLjEuMTAxAP/bAEMACD4+ST5JVVVV"
    "VVVVZF1kaGhoZGRkZGhoaHBwcIODg3BwcGhocHB8fIODj5OPh4eDh5OTm5uburqystnZ"
    "4P/////EAEwAAQEAAAAAAAAAAAAAAAAAAAAGAQEBAAAAAAAAAAAAAAAAAAAGBxABAAAA"
    "AAAAAAAAAAAAAAAAABEBAAAAAAAAAAAAAAAAAAAAAP/AABEIABAAEAMBIgACEQADEQD/"
    "2gAMAwEAAhEDEQA/AIsATX9//9k="
)


def real_jpeg() -> bytes:
    """A genuinely decodable JPEG. See `real_png` for why this matters."""
    return base64.b64decode(_REAL_JPEG_B64)


@pytest.fixture
def replacement_png() -> bytes:
    """A real, decodable replacement image for the happy path."""
    return real_png()


# ---------------------------------------------------------------------------
# In-memory MongoDB substitute
# ---------------------------------------------------------------------------

def _get_path(doc, key):
    """Dotted-path lookup ("legacy.agent_id"), like MongoDB."""
    value = doc
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _has_path(doc, key):
    value = doc
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            return False
        value = value[part]
    return True


def _set_path(doc, key, value):
    """Dotted-path assignment ("upload.state"), creating parents, like MongoDB."""
    parts = key.split(".")
    for part in parts[:-1]:
        child = doc.get(part)
        if not isinstance(child, dict):
            child = {}
            doc[part] = child
        doc = child
    doc[parts[-1]] = value


def _apply_update(doc, update):
    for key, value in update.get("$set", {}).items():
        _set_path(doc, key, value)
    for key, value in update.get("$inc", {}).items():
        _set_path(doc, key, (_get_path(doc, key) or 0) + value)


class FakeCursor:
    """Supports the ``find(...).sort(...).limit(...)`` async-iteration chain."""

    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction=1):
        # Accepts sort("a", -1) and sort([("a", -1), ("b", -1)]); applied
        # last key first so the earlier keys dominate (stable sort).
        keys = field if isinstance(field, list) else [(field, direction)]
        for name, order in reversed(keys):
            self._docs.sort(key=lambda d: _get_path(d, name) or 0, reverse=order == -1)
        return self

    def limit(self, count):
        self._docs = self._docs[:count]
        return self

    def __aiter__(self):
        async def gen():
            for doc in self._docs:
                yield doc

        return gen()


class FakeCollection:
    """Minimal async collection covering the operations the backend uses.

    Deliberately simple: documents are plain dicts in a list. It implements
    just enough of the motor API (``find_one``, ``insert_one``,
    ``update_one``, ``find``, ``create_index``) for the authentication and
    ownership code paths.
    """

    def __init__(self, name):
        self.name = name
        self.docs = []
        self.indexes = []
        self.partial = set()
        self._counter = 0

    def _matches(self, doc, query):
        """Match a document against a query.

        Supports plain equality plus the handful of operators the backend
        actually uses, so a query that works against the real driver also
        works here.
        """
        for key, expected in query.items():
            if key == "$or":
                # The lease filter is an $or over "unclaimed" / "no lease" /
                # "lease expired". Without this the claim query would match
                # nothing and every claim test would pass for the wrong
                # reason.
                if not any(self._matches(doc, clause) for clause in expected):
                    return False
                continue
            if key == "$and":
                if not all(self._matches(doc, clause) for clause in expected):
                    return False
                continue
            actual = _get_path(doc, key)
            if isinstance(expected, dict) and all(k.startswith("$") for k in expected):
                for op, operand in expected.items():
                    if op == "$options":
                        continue
                    if op == "$regex":
                        import re as _re
                        flags = _re.IGNORECASE if "i" in expected.get("$options", "") else 0
                        if not (isinstance(actual, str) and _re.search(operand, actual, flags)):
                            return False
                    elif op == "$type":
                        if operand != "string" or not isinstance(actual, str):
                            return False
                    elif op == "$in":
                        if actual not in operand:
                            return False
                    elif op == "$nin":
                        if actual in operand:
                            return False
                    elif op == "$ne":
                        if actual == operand:
                            return False
                    elif op == "$exists":
                        if _has_path(doc, key) is not bool(operand):
                            return False
                    elif op == "$gt":
                        if not (actual is not None and actual > operand):
                            return False
                    elif op == "$lt":
                        if not (actual is not None and actual < operand):
                            return False
                    elif op == "$lte":
                        if not (actual is not None and actual <= operand):
                            return False
                    elif op == "$gte":
                        if not (actual is not None and actual >= operand):
                            return False
                    else:
                        raise NotImplementedError(
                            f"FakeCollection does not implement {op!r}; add it "
                            f"here rather than changing the query under test"
                        )
            elif actual != expected:
                return False
        return True

    async def find_one(self, query):
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    async def insert_one(self, document):
        from pymongo.errors import DuplicateKeyError

        self._counter += 1
        stored = dict(document)
        stored.setdefault("_id", f"{self.name}-{self._counter}")
        # Honour every unique index that has been declared, and raise the same
        # exception type the real driver raises, so application code that
        # catches DuplicateKeyError is genuinely exercised.
        for field, unique in self.indexes:
            if not unique:
                continue
            if isinstance(field, tuple):
                key = tuple(_get_path(stored, f) for f in field)
                if any(tuple(_get_path(d, f) for f in field) == key for d in self.docs):
                    raise DuplicateKeyError(f"E11000 duplicate key error: {field}")
                continue
            value = stored.get(field)
            if field in self.partial and not isinstance(value, str):
                continue  # partial index: only string values are indexed
            if any(d.get(field) == value for d in self.docs):
                raise DuplicateKeyError(f"E11000 duplicate key error: {field}")
        self.docs.append(stored)

        class Result:
            inserted_id = stored["_id"]

        return Result()

    async def update_one(self, query, update, upsert=False):
        matched = modified = 0
        upserted = None
        for doc in self.docs:
            if self._matches(doc, query):
                matched = 1
                _apply_update(doc, update)
                modified = 1
                break
        if not matched and upsert:
            fresh = {k: v for k, v in query.items() if not k.startswith("$")}
            fresh.update(update.get("$setOnInsert", {}))
            _apply_update(fresh, update)
            upserted = (await self.insert_one(fresh)).inserted_id

        class Result:
            matched_count = matched
            modified_count = modified
            upserted_id = upserted

        return Result()

    async def update_many(self, query, update):
        count = 0
        for doc in self.docs:
            if self._matches(doc, query):
                _apply_update(doc, update)
                count += 1

        class Result:
            matched_count = count
            modified_count = count

        return Result()

    async def find_one_and_update(self, query, update, return_document=False, upsert=False, **_):
        for doc in self.docs:
            if self._matches(doc, query):
                before = dict(doc)
                _apply_update(doc, update)
                return dict(doc) if return_document else before
        if upsert:
            # As MongoDB: start from the query's equality fields, then apply
            # $setOnInsert and the update itself.
            doc = {k: v for k, v in query.items()
                   if not k.startswith("$") and not isinstance(v, dict)}
            for key, value in update.get("$setOnInsert", {}).items():
                _set_path(doc, key, value)
            _apply_update(doc, update)
            self.docs.append(doc)
            return dict(doc) if return_document else None
        return None

    async def delete_one(self, query):
        for index, doc in enumerate(self.docs):
            if self._matches(doc, query):
                del self.docs[index]

                class Result:
                    deleted_count = 1

                return Result()

        class Empty:
            deleted_count = 0

        return Empty()

    async def delete_many(self, query):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._matches(d, query)]

        class Result:
            deleted_count = before - len(self.docs)

        return Result()

    async def find_one_and_delete(self, query):
        for doc in self.docs:
            if self._matches(doc, query):
                self.docs.remove(doc)
                return doc
        return None

    async def insert_many(self, documents):
        for document in documents:
            await self.insert_one(document)

    async def count_documents(self, query=None):
        query = query or {}
        return sum(1 for doc in self.docs if self._matches(doc, query))

    def find(self, query=None):
        query = query or {}
        return FakeCursor(
            [dict(doc) for doc in self.docs if self._matches(doc, query)]
        )

    async def create_index(self, field, unique=False, partialFilterExpression=None, **_):
        """Declare an index.

        Mirrors the real driver in the way that matters here: creating a
        unique index on a collection that already holds duplicates fails.
        """
        from pymongo.errors import DuplicateKeyError

        if isinstance(field, list):
            # Compound index. Uniqueness is honoured (upgrade Phase 3: the
            # per-account job slots depend on a compound unique index).
            field = tuple(name for name, _ in field)
        if partialFilterExpression is not None:
            self.partial.add(field)
        if unique:
            seen = set()
            for doc in self.docs:
                value = (
                    tuple(_get_path(doc, f) for f in field)
                    if isinstance(field, tuple) else doc.get(field)
                )
                if partialFilterExpression is not None and not isinstance(value, str):
                    continue
                if value in seen:
                    raise DuplicateKeyError(
                        f"E11000 duplicate key error: {field} already duplicated"
                    )
                seen.add(value)
        if (field, unique) not in self.indexes:
            self.indexes.append((field, unique))
        return field

    def insert_raw(self, document):
        """Insert bypassing index checks, to seed pre-existing bad data."""
        self._counter += 1
        stored = dict(document)
        stored.setdefault("_id", f"{self.name}-{self._counter}")
        self.docs.append(stored)
        return stored


class FakeDatabase:
    def __init__(self):
        self.collections = {}
        # Set to an exception to make the readiness ping fail, which is how a
        # test simulates an unreachable database without touching the network.
        self.fail_command = None

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = FakeCollection(name)
        return self.collections[name]

    async def command(self, name, *args, **kwargs):
        """The admin-command surface, which the readiness probe uses to ping.

        Mirrors motor: `command("ping")` returns `{"ok": 1}` when the server
        answers, and raises otherwise. Without this the probe would fail with
        AttributeError and the "ready" test would pass for the wrong reason -
        reporting not-ready because the fake was incomplete rather than
        because a dependency was down.
        """
        if self.fail_command is not None:
            raise self.fail_command
        if name == "ping":
            return {"ok": 1}
        return {"ok": 1, "command": name}


_CURRENT_FAKE_DB = [None]


@pytest.fixture
def fake_db(monkeypatch):
    """Patch ``db.get_database`` so every consumer sees one in-memory database.

    Patched on the ``db`` module *and* on the modules that imported the
    function by name, because ``from db import get_database`` binds a separate
    reference.
    """
    import db as db_module

    database = FakeDatabase()
    _CURRENT_FAKE_DB[0] = database

    async def _get_database():
        return database

    monkeypatch.setattr(db_module, "get_database", _get_database)

    # Every module that does `from db import get_database`, which binds its
    # own reference. Phase 8 added remediation_repo; a module missing from
    # this list silently reaches the real MongoDB and the test fails with a
    # connection timeout rather than an assertion.
    for module_name in ("auth", "video_repo", "db_init", "remediation_repo",
                        "sessions", "account_tokens", "project_repo", "frame_store", "job_slots",
                        "policy_repo", "document_repo", "agent", "evaluation", "reports", "shared_limits"):
        if module_name in sys.modules:
            monkeypatch.setattr(
                sys.modules[module_name], "get_database", _get_database, raising=False
            )

    return database


# ---------------------------------------------------------------------------
# Browser-like test clients and sessions (upgrade Phase 2)
# ---------------------------------------------------------------------------

TRUSTED_ORIGIN = "http://localhost:3000"


def _default_origin_client():
    """Every TestClient sends the frontend's Origin by default, as a browser
    does. The API refuses unsafe requests without a trusted Origin, so a test
    that wants to prove that refusal overrides or removes the header."""
    from starlette.testclient import TestClient

    original = TestClient.__init__
    if getattr(original, "_novaflow_origin", False):
        return

    def __init__(self, *args, headers=None, **kwargs):
        merged = {"Origin": TRUSTED_ORIGIN}
        merged.update(headers or {})
        original(self, *args, headers=merged, **kwargs)

    __init__._novaflow_origin = True
    TestClient.__init__ = __init__


_default_origin_client()


def session_headers(database, username, role="client", **user_fields):
    """Create (or reuse) an account and a valid session in the fake database.

    Returns request headers carrying the session cookie and its CSRF token,
    the drop-in replacement for the bearer header the pre-Phase 2 tests used.
    """
    import secrets
    from datetime import datetime, timedelta, timezone

    import sessions
    from config import get_settings

    if database is None:
        database = _CURRENT_FAKE_DB[0]
        assert database is not None, "session_headers(None, ...) needs the fake_db fixture"
    users = database["users"]
    user = next((u for u in users.docs if u.get("username") == username), None)
    if user is None:
        user = users.insert_raw({"username": username, "role": role, "auth_epoch": 0,
                                 "password": "!", "created_at": datetime.now(timezone.utc),
                                 **user_fields})
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    from bson import ObjectId

    database[sessions.COLLECTION].insert_raw({
        "_id": ObjectId(),
        "token_hash": sessions.token_digest(token), "username": username,
        "auth_epoch": user.get("auth_epoch", 0), "csrf_token": csrf,
        "created_at": now, "last_seen_at": now,
        "expires_at": now + timedelta(days=7), "revoked_at": None,
    })
    name = get_settings().session_cookie_name
    return {"Cookie": f"{name}={token}", "X-CSRF-Token": csrf}


@pytest.fixture(autouse=True)
def _reset_account_throttle():
    import auth

    auth.reset_account_throttle()
    yield
    auth.reset_account_throttle()


def media_token_for(username, video_id, role="client"):
    """A media token bound to a fresh, valid session of `username`, exactly as
    a signed-in browser would receive it. Needs the fake_db fixture."""
    import auth

    database = _CURRENT_FAKE_DB[0]
    assert database is not None, "media_token_for needs the fake_db fixture"
    session_headers(database, username, role)
    session_id = str(database["sessions"].docs[-1]["_id"])
    return auth.create_media_token(username, video_id, session_id)


def seed_published_frame(video_id, owner, *, frame_number=3, detections=None,
                         status="audited", timestamp=3.0, attempt=1,
                         width=640, height=360, provider="bedrock"):
    """Write one frame row of `attempt` and mark that attempt published.

    The upgrade Phase 3 replacement for mocking a DynamoDB get_item: results
    live in `frame_store` (MongoDB), and only the published attempt is read
    by findings, remediation and verification. Needs the fake_db fixture and
    an existing video record.
    """
    from datetime import datetime, timezone

    database = _CURRENT_FAKE_DB[0]
    assert database is not None, "seed_published_frame needs the fake_db fixture"
    now = datetime.now(timezone.utc)
    database["analysis_frames"].insert_raw({
        "video_id": video_id, "owner": owner, "attempt": attempt,
        "frame_number": frame_number, "timestamp": timestamp,
        "s3_bucket": "test-bucket",
        "s3_key": f"frames/{video_id}/a{attempt}/frame_{frame_number:04d}.jpg",
        "width": width, "height": height, "status": status,
        "detections": list(detections or []) if status == "audited" else [],
        "provider": provider, "created_at": now, "updated_at": now,
    })
    for doc in database["videos"].docs:
        if doc.get("video_id") == video_id:
            doc["published_attempt"] = attempt
            doc.setdefault("published", {"attempt": attempt, "provider": provider,
                                         "frames_analyzed": 1, "detections": 0})


def username_for(headers):
    """The account behind a session_headers() dict (reads the fake session)."""
    import sessions
    from config import get_settings

    database = _CURRENT_FAKE_DB[0]
    name = get_settings().session_cookie_name
    token = headers["Cookie"].split(f"{name}=", 1)[1].split(";", 1)[0]
    digest = sessions.token_digest(token)
    for doc in database[sessions.COLLECTION].docs:
        if doc.get("token_hash") == digest:
            return doc["username"]
    raise AssertionError("no session for these headers")


def seed_finalized_video(owner, filename="clip.mp4", data=b"fake-video-bytes",
                         project_id=None, video_id=None, headers=None):
    """A video whose direct upload has been FINALIZED (upgrade Phase 3).

    Stores the bytes in the fake S3 under the server key and records the
    finalized identity (ETag + VersionId) exactly as `video_uploads.finalize`
    does. Returns the shape the retired /upload-reel returned, plus a
    playback URL whose media token is bound to a fresh session of `owner`.
    """
    import hashlib
    import secrets
    from datetime import datetime, timezone

    import aws_resources
    import source_store

    database = _CURRENT_FAKE_DB[0]
    assert database is not None, "seed_finalized_video needs the fake_db fixture"
    extension = filename.rsplit(".", 1)[-1].lower()
    video_id = video_id or f"vid_{secrets.token_hex(4)}"
    key = aws_resources.source_key(video_id, extension)
    bucket = aws_resources.media_bucket()
    store = source_store._client
    store.objects[(bucket, key)] = bytes(data)
    store._bump_version(bucket, key)
    now = datetime.now(timezone.utc)
    database["videos"].insert_raw({
        "video_id": video_id, "owner": owner, "project_id": project_id,
        "stored_filename": f"{video_id}.{extension}", "original_filename": filename,
        "extension": extension, "content_type": source_store.content_type_for(extension),
        "size_bytes": len(data), "s3_bucket": bucket, "s3_key": key,
        "s3_etag": '"%s"' % hashlib.md5(bytes(data)).hexdigest(),
        "s3_version_id": store._versions[(bucket, key)],
        "upload": {"state": "complete", "staging_purged": True},
        "status": "uploaded", "attempt": 0, "recovered_count": 0,
        "claim_id": None, "lease_expires_at": None, "not_before": None,
        "published_attempt": None, "cancel_requested": False,
        "created_at": now, "updated_at": now,
    })
    if headers is not None:
        # Bound to the CALLER'S session, as the upload response's link was, so
        # signing that session out ends this playback grant.
        import auth
        import sessions
        from config import get_settings

        name = get_settings().session_cookie_name
        raw = headers["Cookie"].split(f"{name}=", 1)[1].split(";", 1)[0]
        digest = sessions.token_digest(raw)
        sid = next(str(d["_id"]) for d in database[sessions.COLLECTION].docs
                   if d.get("token_hash") == digest)
        token = auth.create_media_token(owner, video_id, sid)
    else:
        token = media_token_for(owner, video_id)
    return {
        "video_id": video_id,
        "stored_filename": f"{video_id}.{extension}",
        "filename": f"{video_id}.{extension}",
        "video_url": f"http://localhost:8000/uploads/{video_id}.{extension}?access_token={token}",
    }


class SeededUpload:
    """Stands in for the retired /upload-reel response in older tests."""

    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

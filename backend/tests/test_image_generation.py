"""Local replacement-image generation (ADR 0026).

Route and provider contract with a scripted generator (runs everywhere);
the `requires_local_model` tests run the REAL pinned model (4.1 GB, CPU)
and are deselected in CI like ADR 0021's."""

from __future__ import annotations

import os

import pytest

import image_provider
import local_image
from conftest import real_png
from test_remediation_execution import (  # noqa: F401 - fixtures
    _reset_config,
    alice,
    approve,
    client,
    frame_row,
    frames_with,
    propose,
    seed,
)


def gen(client, headers, rid, instruction="a can"):
    with frames_with(frame_row()):
        return client.post(f"/remediations/{rid}/generate", json={"instruction": instruction},
                           headers=headers)


@pytest.fixture
def scripted(monkeypatch):
    calls = []

    def generate(instruction, *, seed):
        calls.append((instruction, seed))
        return real_png(64, 64, (30, 120, 220)), {"model_id": local_image.MODEL_ID}

    monkeypatch.setenv("REMEDIATION_IMAGE_PROVIDER", "local")
    image_provider.reset_provider()
    monkeypatch.setattr(image_provider, "get_provider",
                        lambda: image_provider.LocalImageProvider(generate=generate))
    return calls


def _approved(client, alice, fake_db, fake_s3):
    seed(fake_db, fake_s3)
    rid = propose(client, alice).json()["remediation_id"]
    approve(client, alice, rid)
    return rid


def test_a_generated_image_is_attached_with_its_provenance(client, fake_db, fake_s3, alice, scripted):
    rid = _approved(client, alice, fake_db, fake_s3)
    r = gen(client, alice, rid, "  a plain blue   soda can, studio light ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "asset_ready" and body["asset_source"] == "generated"
    assert body["asset_generation"] == {"provider": "local", "model_id": local_image.MODEL_ID,
                                        "instruction": "a plain blue soda can, studio light"}
    assert scripted[0][0] == "a plain blue soda can, studio light"
    # Generating builds nothing: the video is untouched until an explicit build.
    assert body["has_output"] is False and body["is_compliance_claim"] is False


def test_generation_needs_an_approved_record(client, fake_db, fake_s3, alice, scripted):
    seed(fake_db, fake_s3)
    rid = propose(client, alice).json()["remediation_id"]
    r = gen(client, alice, rid, "a can")
    assert r.status_code == 409 and scripted == []


def test_another_owner_cannot_generate(client, fake_db, fake_s3, alice, scripted):
    from conftest import session_headers

    rid = _approved(client, alice, fake_db, fake_s3)
    r = gen(client, session_headers(None, "mallory"), rid, "a can")
    assert r.status_code == 404 and scripted == []


@pytest.mark.parametrize("instruction", ["", "ab", "x" * 301])
def test_the_instruction_is_bounded(client, fake_db, fake_s3, alice, scripted, instruction):
    rid = _approved(client, alice, fake_db, fake_s3)
    r = gen(client, alice, rid, instruction)
    assert r.status_code == 422 and scripted == []


def test_output_that_is_not_an_image_is_refused(client, fake_db, fake_s3, alice, monkeypatch):
    monkeypatch.setattr(image_provider, "get_provider", lambda: image_provider.LocalImageProvider(
        generate=lambda instruction, seed: (b"\x89PNG\r\n\x1a\n" + b"\0" * 64, {})))
    rid = _approved(client, alice, fake_db, fake_s3)
    r = gen(client, alice, rid, "a can")
    assert r.status_code in (422, 502), r.text
    assert client.get(f"/remediations/{rid}", headers=alice).json()["state"] == "approved"


def test_a_second_generation_waits_its_turn(client, fake_db, fake_s3, alice, scripted):
    import remediation_routes

    rid = _approved(client, alice, fake_db, fake_s3)
    assert remediation_routes._generation_slot.acquire(blocking=False)
    try:
        r = gen(client, alice, rid, "a can")
    finally:
        remediation_routes._generation_slot.release()
    assert r.status_code == 409 and "Another image" in r.json()["detail"] and scripted == []


def test_without_the_model_generation_is_reported_unavailable(client, fake_db, fake_s3, alice,
                                                              monkeypatch):
    monkeypatch.setenv("REMEDIATION_IMAGE_PROVIDER", "local")
    monkeypatch.setattr(local_image, "model_dir", lambda: (_ for _ in ()).throw(
        local_image.ImageModelUnavailable("not downloaded")))
    image_provider.reset_provider()
    status = image_provider.provider_status()
    assert status["provider"] == "local" and status["available"] is False
    assert "local_image.py --fetch" in status["reason"]
    rid = _approved(client, alice, fake_db, fake_s3)
    r = gen(client, alice, rid, "a can")
    assert r.status_code == 503


def test_the_execute_route_never_generates(client, fake_db, fake_s3, alice, scripted):
    rid = _approved(client, alice, fake_db, fake_s3)
    r = client.post(f"/remediations/{rid}/execute", headers=alice)
    assert r.status_code == 409 and "Generate one" in r.json()["detail"] and scripted == []


# --- pipeline pieces ------------------------------------------------------------

def test_the_lcm_schedule_and_guidance_embedding():
    assert local_image.lcm_timesteps(4) == [999, 759, 519, 279]
    emb = local_image._guidance_embedding(7.0)
    assert emb.shape == (1, 256) and abs(float(emb[0, 0]) - __import__("math").sin(7000.0)) < 1e-6


def test_a_missing_or_altered_model_file_is_refused(tmp_path):
    with pytest.raises(local_image.ImageModelUnavailable, match="missing"):
        local_image.verify_model_dir(tmp_path)
    for name in [*local_image.FILES, *local_image.TEXT_FILES]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    with pytest.raises(local_image.ImageModelUnavailable, match="checksum"):
        local_image.verify_model_dir(tmp_path)


# --- REAL model ---------------------------------------------------------------------

REQUIRED = os.getenv("NOVAFLOW_REQUIRE_LOCAL_MODEL") == "1"


@pytest.fixture(scope="module")
def real_model():
    try:
        local_image.verify_model_dir(local_image.model_dir())
    except local_image.ImageModelUnavailable as exc:
        if REQUIRED:
            pytest.fail(str(exc))
        pytest.skip(str(exc))


@pytest.mark.requires_local_model
def test_the_tokenizer_matches_clip(real_model):
    tok = local_image.ClipTokenizer(local_image.model_dir() / "tokenizer/vocab.json",
                                    local_image.model_dir() / "tokenizer/merges.txt")
    ids = tok.encode("A photo of a cat")[0].tolist()
    assert ids[:7] == [49406, 320, 1125, 539, 320, 2368, 49407] and len(ids) == 77


@pytest.mark.requires_local_model
def test_the_real_model_generates_a_valid_distinct_image(real_model):
    import cv2
    import numpy as np

    a, info = local_image.generate("a red soda can on a white table, product photo", seed=1)
    b, _ = local_image.generate("a red soda can on a white table, product photo", seed=2)
    assert image_provider.validate_image_bytes(a) == "image/png"
    image = cv2.imdecode(np.frombuffer(a, np.uint8), cv2.IMREAD_COLOR)
    assert image.shape == (512, 512, 3)
    assert float(image.std()) > 20            # not blank or a flat colour
    assert a != b                             # the seed matters: genuinely sampled
    assert info["model_id"] == local_image.MODEL_ID and info["steps"] == 4

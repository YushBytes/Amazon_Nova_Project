"""Evaluation harness (upgrade Phase 9): metric math, matching rules, empty
denominators, the dataset contract, and a real FFmpeg run with the test
provider. No billed provider is ever called."""

from __future__ import annotations

import pytest

import evaluation
from evaluation import Annotation, Clip

BOX = [120.0, 560.0, 420.0, 900.0]


def truth(cat="competitor_branding", start=0.0, end=4.0, box=BOX):
    return Annotation(category=cat, start=start, end=end, box=box)


def pred(cat="competitor_branding", box=BOX, conf=0.9):
    return {"category_key": cat, "bounding_box": box, "confidence": conf}


def test_iou_and_wilson_math():
    assert evaluation.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert evaluation.iou([0, 0, 10, 10], [0, 5, 10, 15]) == pytest.approx(1 / 3)
    assert evaluation.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    lo, hi = evaluation.wilson(8, 10)
    assert 0.49 < lo < 0.5 and 0.94 < hi < 0.95
    assert evaluation.wilson(0, 0) is None


def test_empty_denominators_are_undefined_never_zero_or_one():
    s = evaluation.summarize(0, 0, 0)
    assert s["precision"] is None and s["recall"] is None and s["f1"] is None
    assert s["precision_ci95"] is None
    only_fn = evaluation.summarize(0, 0, 3)
    assert only_fn["precision"] is None and only_fn["recall"] == 0.0


def test_matching_requires_category_time_and_overlap():
    truths = [truth(), truth("unsafe_content", 2.0, 3.0, [500, 100, 850, 400])]
    m = evaluation.match_frame(1.0, truths, [pred(), pred("unsafe_content"), pred(box=[0, 0, 50, 50])])
    assert len(m["tp"]) == 1                      # the right box and category
    assert len(m["fp"]) == 2                      # wrong time for unsafe; wrong place for the 2nd
    assert m["fn"] == []                          # unsafe_content is not active at 1.0 s
    later = evaluation.match_frame(2.5, truths, [])
    assert len(later["fn"]) == 2


def test_an_unlocalized_prediction_matches_on_category_and_time_and_is_counted():
    m = evaluation.match_frame(1.0, [truth()], [pred(box=None)])
    assert len(m["tp"]) == 1 and m["unlocalized"] == 1 and m["tp"][0]["iou"] is None


def test_one_truth_is_matched_at_most_once():
    m = evaluation.match_frame(1.0, [truth()], [pred(), pred(conf=0.5)])
    assert len(m["tp"]) == 1 and len(m["fp"]) == 1


def test_an_object_between_samples_is_unsampled_not_a_model_miss():
    clip = Clip(id="x", split="test", seconds=4, objects=[truth(start=1.3, end=1.7)])
    r = evaluation.evaluate_clip(clip, [(0.0, []), (1.0, []), (2.0, []), (3.0, [])])
    assert r["events_unsampled"] == [0] and r["fn"] == 0


def test_the_dataset_is_versioned_split_and_valid():
    dataset, digest = evaluation.load_dataset()
    assert dataset.version == "dataset-v1" and len(digest) == 64
    splits = {c.split for c in dataset.clips}
    assert splits == {"dev", "test"}
    ids = [c.id for c in dataset.clips]
    assert len(ids) == len(set(ids))              # no clip in two splits (no leakage)
    for clip in dataset.clips:
        for obj in clip.objects:
            assert obj.category in dataset.categories and obj.end <= clip.seconds


def test_a_billed_provider_is_refused_without_explicit_permission():
    class Billed:
        name = "bedrock"
        model_id = "amazon.nova-pro-v1:0"

    with pytest.raises(PermissionError):
        evaluation.run("test", provider=Billed())


@pytest.mark.requires_ffmpeg
def test_a_real_run_with_the_test_provider_is_reproducible_and_labelled(monkeypatch):
    from analysis_provider import FixtureProvider
    from media import ffmpeg_or_skip

    ffmpeg_or_skip()
    monkeypatch.delenv("FRAME_SAMPLING_PROFILE", raising=False)
    first = evaluation.run("test", provider=FixtureProvider("standard", 0))
    second = evaluation.run("test", provider=FixtureProvider("standard", 0))
    assert first["metrics"] == second["metrics"]          # deterministic end to end
    assert first["is_test_provider"] and "SCRIPTED" in first["limitations"]
    m = first["metrics"]
    assert m["tp"] + m["fn"] == m["recall_n"] and m["tp"] + m["fp"] == m["precision_n"]
    assert first["frames"] == sum(c["frames"] for c in first["per_clip"])
    assert first["dataset_sha256"] and first["matcher_version"] == "match-v1"
    # The 0.4 s event in c07 falls between 1 fps samples: a sampling miss.
    c07 = next(c for c in first["per_clip"] if c["clip"] == "c07")
    assert c07["events_unsampled"] == [0]



@pytest.mark.requires_ffmpeg
def test_runs_are_saved_and_readable_by_signed_in_accounts_only(fake_db):
    import anyio
    from fastapi.testclient import TestClient

    import app as app_module
    from analysis_provider import FixtureProvider
    from conftest import session_headers

    doc = evaluation.run("dev", provider=FixtureProvider("standard", 0))
    anyio.run(evaluation.save, doc)
    client = TestClient(app_module.app, raise_server_exceptions=False)
    assert client.get("/evaluations").status_code == 401
    alice = session_headers(fake_db, "alice")
    listed = client.get("/evaluations", headers=alice).json()["items"]
    assert listed[0]["run_id"] == doc["run_id"] and listed[0]["is_test_provider"]
    detail = client.get(f"/evaluations/{doc['run_id']}", headers=alice).json()
    assert detail["metrics"]["per_category"]["competitor_branding"]["precision_n"] >= 0
    assert len(detail["per_clip"]) == 4
    assert client.get("/evaluations/eval_missing", headers=alice).status_code == 404

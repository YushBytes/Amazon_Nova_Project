"""On-screen text recognition, speech transcription and audio-rule checks
(ADR 0020). Pure logic first; then the REAL engines on a synthetic clip with
known text and known speech (real FFmpeg, RapidOCR and Whisper base.en).

Locally a missing FFmpeg, synthesiser or model download skips; with
NOVAFLOW_REQUIRE_INTEGRATION=1 (CI) each is a failure.
"""

from __future__ import annotations

import importlib.metadata
import os

import pytest

import brand_policy
import config
import media_text
from media import ON_SCREEN, SPOKEN, requires_ffmpeg

REQUIRED = os.getenv("NOVAFLOW_REQUIRE_INTEGRATION") == "1"


@pytest.fixture(autouse=True)
def _fresh():
    media_text.reset()
    yield
    media_text.reset()


# --- phrase matching ------------------------------------------------------------

SEGMENTS = [
    {"start": 0.0, "end": 2.1, "text": "Try Northwind Cola today."},
    {"start": 2.1, "end": 5.8, "text": "It's the best drink in the world, GUARANTEED!"},
]


@pytest.mark.parametrize("phrase,start", [
    ("guaranteed", 2.1), ("Northwind cola", 0.0), ("it's the best", 2.1),
    ("best drink in the world", 2.1), ("it’s the best", 2.1),
])
def test_a_phrase_matches_whole_words_case_insensitively(phrase, start):
    assert media_text.find_phrase(phrase, SEGMENTS)["start"] == start


@pytest.mark.parametrize("phrase", ["guarantee", "cola today it", "world guaranteed now",
                                    "drinks", "", "!!!"])
def test_partial_words_and_absent_sequences_never_match(phrase):
    assert media_text.find_phrase(phrase, SEGMENTS) is None


# --- on-screen text summary --------------------------------------------------------

def _frame(number, ts, lines, status="read"):
    return {"frame_number": number, "timestamp": ts, "ocr_status": status,
            "ocr_text": [{"text": t, "confidence": c, "box": [1, 2, 3, 4]} for t, c in lines]}


def test_the_summary_groups_lines_across_frames_with_when_they_were_seen():
    frames = [_frame(2, 2.0, [("NORTHWIND COLA", 0.9)]),
              _frame(1, 1.0, [("Northwind  cola", 0.95), ("SALE", 0.7)]),
              _frame(3, 3.0, [], status="failed"),
              _frame(4, 4.0, [], status="disabled")]
    summary = media_text.summarize_text(frames)
    assert summary["frames_read"] == 2 and summary["frames_failed"] == 1
    assert summary["items"][0]["text"] == "Northwind  cola"    # the first occurrence's text
    by_text = {i["text"].lower().replace("  ", " "): i for i in summary["items"]}
    cola = by_text["northwind cola"]
    assert (cola["first_seen"], cola["last_seen"], cola["frames"]) == (1.0, 2.0, 2)
    assert cola["confidence"] == 0.95 and cola["frame_number"] == 1
    assert by_text["sale"]["frames"] == 1
    assert summary["truncated"] is False and summary["engine"] == media_text.OCR_ENGINE_ID


def test_the_summary_is_bounded():
    frames = [_frame(i, float(i), [(f"line {i}", 0.9)]) for i in range(250)]
    summary = media_text.summarize_text(frames)
    assert len(summary["items"]) == media_text.TEXT_SUMMARY_MAX_ITEMS
    assert summary["truncated"] is True


def test_boxes_use_the_normalised_finding_space():
    box = media_text._normalised_box([[128, 72], [640, 72], [640, 144], [128, 144]], 1280, 720)
    assert box == [100.0, 100.0, 200.0, 500.0]
    assert media_text._normalised_box([[5, 5], [5, 5], [5, 5], [5, 5]], 100, 100) is None


def test_the_ocr_engine_id_names_the_installed_version():
    assert media_text.OCR_ENGINE_ID.startswith(f"rapidocr-{importlib.metadata.version('rapidocr')}/")


# --- audio rules ----------------------------------------------------------------

def _audio_rule(**extra):
    return {"rule_id": "r_0123456789", "kind": "audio_content", "title": "No guarantees",
            "category": "claims", "severity": "high", "description": "", **extra}


def test_phrases_are_validated_bounded_and_deduplicated():
    rules, issues = brand_policy.validate_rules([_audio_rule(phrases=["Guaranteed", "guaranteed",
                                                                      "risk free"])])
    assert not issues and rules[0].phrases == ["Guaranteed", "risk free"]
    assert rules[0].phrase_mode == "prohibited"          # the default
    _, issues = brand_policy.validate_rules([_audio_rule(phrases=[f"p{i}x" for i in range(11)])])
    assert issues
    _, issues = brand_policy.validate_rules([_audio_rule(phrases=["<script>"])])
    assert issues
    # Visual rules take listed text since ADR 0030; file-property rules never do.
    _, issues = brand_policy.validate_rules([{**_audio_rule(phrases=["x y"]),
                                              "kind": "media", "check": "audio", "value": "required"}])
    assert any("only audio and visual rules take phrases" in i.message for i in issues)


def test_a_rule_saved_before_adr_0020_keeps_its_content_hash():
    old = {"rule_id": "r_0123456789", "kind": "audio_content", "title": "No profanity",
           "category": "language", "severity": "high", "description": "Spoken profanity.",
           "check": None, "value": None}
    rule = brand_policy.Rule.model_validate(old)
    assert rule.stored() == old
    assert brand_policy.content_sha256([rule]) == brand_policy.content_sha256([old])


TRANSCRIPT = {"status": "transcribed", "segments": SEGMENTS}


@pytest.mark.parametrize("rule,transcript,status,fragment", [
    (_audio_rule(), TRANSCRIPT, "not_checked", "lists no phrases"),
    (_audio_rule(phrases=["guaranteed"]), {"status": "no_audio"}, "not_checked", "no audio track"),
    (_audio_rule(phrases=["guaranteed"]), {"status": "disabled"}, "not_checked", "not enabled"),
    (_audio_rule(phrases=["guaranteed"]), {"status": "failed"}, "not_checked", "could not be transcribed"),
    (_audio_rule(phrases=["guaranteed"]), None, "not_checked", "No transcript"),
    (_audio_rule(phrases=["guaranteed", "risk free"]), TRANSCRIPT, "findings", "at 2.1 s"),
    (_audio_rule(phrases=["risk free"]), TRANSCRIPT, "no_findings", "can miss or mishear"),
    (_audio_rule(phrases=["drink responsibly"], phrase_mode="required"), TRANSCRIPT,
     "not_observed", "can miss or mishear"),
    (_audio_rule(phrases=["Northwind Cola"], phrase_mode="required"), TRANSCRIPT,
     "observed", "at 0.0 s"),
])
def test_audio_outcomes_never_claim_more_than_the_transcript_shows(rule, transcript, status, fragment):
    [outcome] = brand_policy.evaluate([rule], {}, [], transcript)
    assert outcome["status"] == status and fragment in outcome["detail"]
    assert outcome["status"] != "passed"


def test_audio_rules_with_phrases_count_as_deterministic():
    counts = brand_policy.classify([_audio_rule(), _audio_rule(rule_id="r_1123456789",
                                                               phrases=["guaranteed"])])
    assert counts == {"model_judged": 0, "deterministic": 1, "not_checked": 1}


# --- engine integrity and configuration ---------------------------------------------

def test_a_tampered_transcription_model_is_refused(tmp_path, monkeypatch):
    for name in media_text.ASR_FILES:
        (tmp_path / name).write_bytes(b"not the model")
    monkeypatch.setenv("TRANSCRIPTION_MODEL_DIR", str(tmp_path))
    with pytest.raises(media_text.MediaTextUnavailable, match="checksum"):
        media_text._asr()
    with pytest.raises(media_text.MediaTextUnavailable):        # remembered, not retried
        media_text._asr()


def test_engine_configuration(monkeypatch):
    monkeypatch.delenv("OCR_PROVIDER", raising=False)
    assert config.load_ocr_provider() == "local"
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "aws")
    with pytest.raises(config.ConfigurationError):
        config.load_transcription_provider()


def test_an_undecodable_frame_is_an_error_not_an_empty_result():
    with pytest.raises(media_text.MediaTextError):
        media_text.recognize_text(b"not an image")


# --- the real engines ------------------------------------------------------------

@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    from media import ffmpeg_or_skip, make_text_speech_clip

    ffmpeg_or_skip()
    return make_text_speech_clip(tmp_path_factory.mktemp("media") / "speech.mp4")


@requires_ffmpeg
def test_ocr_reads_the_text_drawn_on_a_frame(tmp_path):
    import subprocess

    from media import FFMPEG

    frame = tmp_path / "frame.jpg"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=white:size=1280x720:d=1",
                    "-vf", f"drawtext=text='{ON_SCREEN}':fontsize=64:fontcolor=black:"
                           "x=(w-tw)/2:y=(h-th)/2", "-frames:v", "1", str(frame)],
                   check=True, timeout=60)
    lines = media_text.recognize_text(frame.read_bytes())
    assert [line["text"] for line in lines] == [ON_SCREEN]
    ymin, xmin, ymax, xmax = lines[0]["box"]
    assert 350 < (ymin + ymax) / 2 < 650 and 300 < (xmin + xmax) / 2 < 700   # centred
    assert lines[0]["confidence"] >= media_text.OCR_MIN_CONFIDENCE


@requires_ffmpeg
def test_a_blank_frame_yields_no_text(tmp_path):
    import subprocess

    from media import FFMPEG

    frame = tmp_path / "blank.jpg"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=white:size=640x360:d=1", "-frames:v", "1", str(frame)],
                   check=True, timeout=60)
    assert media_text.recognize_text(frame.read_bytes()) == []


def _transcribe_or_skip(path):
    try:
        return media_text.transcribe(str(path), timeout=60)
    except media_text.MediaTextUnavailable as exc:
        if REQUIRED:
            pytest.fail(f"The transcription model is required but unavailable: {exc}")
        pytest.skip(f"Transcription model unavailable: {exc}")


@requires_ffmpeg
def test_transcription_recovers_the_spoken_words_with_timestamps(clip):
    result = _transcribe_or_skip(clip)
    words = " ".join(s["text"] for s in result["segments"]).lower()
    for phrase in ("northwind cola", "best drink in the world", "guaranteed"):
        assert phrase in words, (phrase, words)
    assert result["model"] == media_text.ASR_MODEL_ID and result["language"] == "en"
    assert all(0 <= s["start"] < s["end"] <= 6.5 for s in result["segments"])


@requires_ffmpeg
def test_silence_is_transcribed_as_nothing_not_invented_words(tmp_path):
    import subprocess

    from media import FFMPEG

    silent = tmp_path / "silent.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:size=320x240:rate=25:duration=4", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", "4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(silent)], check=True, timeout=60)
    assert _transcribe_or_skip(silent)["segments"] == []


# --- end to end through the pipeline ---------------------------------------------

@requires_ffmpeg
def test_the_pipeline_publishes_text_and_transcript_and_checks_audio_rules(
        clip, tmp_path, monkeypatch, fake_db, fake_s3):
    import anyio
    from fastapi.testclient import TestClient

    import app as app_module
    import frame_store
    import pipeline
    import policy_repo
    import project_repo
    import video_repo
    from analysis_provider import FixtureProvider
    from conftest import seed_finalized_video, session_headers

    monkeypatch.setenv("OCR_PROVIDER", "local")
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "local")
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    config.reset_settings_cache()
    _transcribe_or_skip(clip)                       # model present (or skip/fail)
    rules = [
        _audio_rule(phrases=["guaranteed"]),
        _audio_rule(rule_id="r_1123456789", title="Say the name", phrases=["Northwind Cola"],
                    phrase_mode="required"),
        _audio_rule(rule_id="r_2123456789", title="Unlisted"),
    ]

    async def setup():
        pid = (await project_repo.create("alice", "Launch", ""))["project_id"]
        doc = await policy_repo.create("alice", "Audio", "")
        valid, issues = brand_policy.validate_rules(rules)
        assert not issues
        doc = await policy_repo.conditional_update(
            doc["policy_id"], "alice", revision=1, lifecycle="active",
            changes={"draft_rules": [r.stored() for r in valid]})
        await policy_repo.publish(doc, "alice")
        from db import get_database

        await (await get_database())["projects"].update_one(
            {"project_id": pid},
            {"$set": {"policy": {"policy_id": doc["policy_id"], "version": 1, "name": "Audio"}}})
        return seed_finalized_video("alice", data=clip.read_bytes(), project_id=pid)["video_id"]

    vid = anyio.run(setup)
    anyio.run(pipeline.submit, vid)
    result = anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("clean", 0)))
    assert result["state"] == "completed"

    record = anyio.run(video_repo.get_video, vid)
    rows = anyio.run(frame_store.attempt_frames, vid, record["published_attempt"])
    assert all(r["ocr_status"] == "read" and r["ocr_engine"] == media_text.OCR_ENGINE_ID
               for r in rows)
    assert not [r for r in rows if r["timestamp"] < 1 and r["ocr_text"]]   # text starts at 1 s

    view = TestClient(app_module.app).get(f"/videos/{vid}",
                                          headers=session_headers(fake_db, "alice")).json()
    result = view["result"]
    text = result["on_screen_text"]
    assert [i["text"] for i in text["items"]] == [ON_SCREEN]
    assert text["items"][0]["first_seen"] >= 1 and text["frames_read"] == len(rows)
    transcript = result["transcript"]
    assert transcript["status"] == "transcribed" and transcript["segments"]
    assert "guaranteed" in " ".join(s["text"] for s in transcript["segments"]).lower()
    checks = {c["rule_id"]: c for c in result["policy"]["rule_checks"]}
    assert checks["r_0123456789"]["status"] == "findings"
    assert checks["r_1123456789"]["status"] == "observed"
    assert checks["r_2123456789"]["status"] == "not_checked"
    rule_view = next(r for r in result["policy"]["rules"] if r["rule_id"] == "r_1123456789")
    assert rule_view["phrases"] == ["Northwind Cola"] and rule_view["phrase_mode"] == "required"


def test_the_ocr_engine_is_part_of_the_reuse_identity(monkeypatch):
    import pipeline
    from analysis_provider import FixtureProvider

    common = dict(record={"s3_etag": "e"}, source_sha256="s", frame_sha256="f", frame_number=1,
                  timestamp=0.0, provider=FixtureProvider("standard", 0))
    monkeypatch.setenv("OCR_PROVIDER", "none")
    off = pipeline.frame_fingerprint(**common)
    monkeypatch.setenv("OCR_PROVIDER", "local")
    assert pipeline.frame_fingerprint(**common) != off


def test_spoken_text_is_never_sent_to_the_vision_model():
    # The transcript and recognised text are evidence for display and phrase
    # matching only; the compiled instructions contain neither.
    rules, _ = brand_policy.validate_rules([_audio_rule(phrases=["guaranteed"])])
    assert "guaranteed" not in brand_policy.compile_instructions(rules)
    assert SPOKEN not in brand_policy.compile_instructions(rules)


def test_concurrent_frames_never_run_the_ocr_engine_at_the_same_time(monkeypatch):
    import threading
    import time
    from types import SimpleNamespace

    from conftest import real_png

    active, peak = [0], [0]
    guard = threading.Lock()

    def engine(_image):
        with guard:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        with guard:
            active[0] -= 1
        return SimpleNamespace(txts=(), scores=(), boxes=None)

    monkeypatch.setattr(media_text, "_ocr", lambda: engine)
    threads = [threading.Thread(target=media_text.recognize_text, args=(real_png(),))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 1


# --- phrase normalization (ADR 0020 addendum, phrase-norm-v1) -----------------

def _seg(text):
    return [{"start": 1.0, "end": 3.0, "text": text}]


@pytest.mark.parametrize("phrase, said", [
    ("under twelve years", "Not for children under 12 years old."),
    ("under 12 years", "Not for children under twelve years old."),
    ("twenty-one", "You must be 21 to enter."),
    ("one hundred and five", "It costs 105 dollars."),
    ("a hundred bottles", "We sold 100 bottles."),
    ("one thousand", "Over 1,000 people agree."),
    ("fifty percent off", "Everything is 50% off today."),
    ("new flavour", "Try the new flavor now."),
    ("don't drink", "Please don’t drink and drive."),
    ("northwind cola", "ＮＯＲＴＨＷＩＮＤ COLA tastes great"),
    ("the twelfth day", "On the 12th day of sales"),
    ("R&D", "Our R and D team built it."),
])
def test_equivalent_spoken_forms_match(phrase, said):
    assert media_text.find_phrase(phrase, _seg(said)) is not None, media_text.normalize_words(said)


@pytest.mark.parametrize("phrase, said", [
    ("twelve", "It weighs 120 grams."),           # a different number
    ("twenty", "You must be 21 to enter."),        # 21 is not 20
    ("colour", "Keep the drinks cooler."),         # no fuzzy matching
    ("cola", "Two colas please."),                 # no stemming
    ("one", "Someone left early."),                # whole words only
    ("guaranteed", "This is not a guarantee."),
    ("free beer", "Free drinks and beer later."),   # the sequence must be contiguous
])
def test_near_misses_do_not_match(phrase, said):
    assert media_text.find_phrase(phrase, _seg(said)) is None


def test_the_matched_words_are_shown_as_evidence():
    rule = brand_policy.Rule(rule_id="r_00000000d4", kind="audio_content", title="Age claim",
                             category="claims", severity="high", phrases=["twelve years"])
    status, detail = brand_policy._audio_outcome(
        rule, {"status": "transcribed", "segments": _seg("For ages under 12 years.")})
    assert status == "findings"
    assert "“twelve years” at 1.0 s" in detail and "“For ages under 12 years.”" in detail

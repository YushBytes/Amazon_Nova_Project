"""The model-output parser (`detections.py`): untrusted input in, validated
findings out. Carried over from the former test_pipeline_analysis.py, whose
Bedrock and DynamoDB tests were replaced in upgrade Phase 3 - the parser itself
is unchanged except that it is now STRICT (no `violations` list is malformed,
never "clean") and maps categories onto the baseline policy."""

from __future__ import annotations

import json

import pytest

from detections import (
    MAX_DETECTIONS_PER_FRAME,
    AnalysisParseError,
    BoundingBox,
    Detection,
    FrameAnalysis,
    category_key,
    extract_json_object,
    failed_analysis,
    parse_frame_analysis,
)

GOOD_RESPONSE = json.dumps({
    "scene_description": "A street with a billboard.",
    "violations": [{
        "category": "competitor_logo", "description": "Rival logo on a billboard",
        "confidence": 0.91, "bounding_box": [100, 200, 300, 400], "risk_level": "High",
    }],
    "recommendation": "Blur the billboard.",
})


def test_valid_response_is_parsed_into_detections():
    result = parse_frame_analysis(GOOD_RESPONSE)
    assert result.ok and result.detection_count == 1
    detection = result.detections[0]
    assert detection.category == "competitor_logo"
    assert detection.category_key == "competitor_branding"
    assert detection.confidence == pytest.approx(0.91)
    assert detection.bounding_box == [100.0, 200.0, 300.0, 400.0]
    assert detection.risk_level == "high"


def test_clean_frame_is_a_successful_parse_with_no_detections():
    result = parse_frame_analysis('{"scene_description":"empty","violations":[]}')
    assert result.ok and result.detection_count == 0 and result.error is None


@pytest.mark.parametrize("text", ["", "   ", "no json at all", "I cannot analyse this image.", "{unclosed"])
def test_unparseable_response_raises(text):
    with pytest.raises(AnalysisParseError):
        parse_frame_analysis(text)


@pytest.mark.parametrize("payload", ['{"error": "refused"}', '{"scene_description": "x"}'])
def test_an_object_without_a_findings_list_is_malformed_not_clean(payload):
    """Strict since Phase 3: a refusal or an error object never reads as clean."""
    with pytest.raises(AnalysisParseError):
        parse_frame_analysis(payload)


def test_multiple_json_objects_are_handled():
    text = 'Thinking: {"step":1} Result: {"violations":[],"scene_description":"ok"} done'
    assert parse_frame_analysis(text).scene_description == "ok"


def test_fenced_code_block_is_handled():
    assert parse_frame_analysis("```json\n" + GOOD_RESPONSE + "\n```").detection_count == 1


def test_braces_inside_strings_do_not_break_parsing():
    text = '{"scene_description":"a sign reading {SALE}","violations":[]}'
    assert "{SALE}" in parse_frame_analysis(text).scene_description


def test_violations_not_a_list_is_a_parse_error():
    with pytest.raises(AnalysisParseError):
        parse_frame_analysis('{"violations":"lots"}')


def test_a_single_violation_object_is_accepted():
    assert parse_frame_analysis('{"violations":{"category":"logo","description":"x"}}').detection_count == 1


@pytest.mark.parametrize("box", [
    [400, 400, 100, 100], [0, 0, 0, 0], [-5, 10, 50, 60], [10, 10, 5000, 60],
    [1, 2, 3], [1, 2, 3, 4, 5], ["a", "b", "c", "d"], [1, 2, 3, None],
    [True, False, True, False], "100,200,300,400", None,
])
def test_unusable_bounding_boxes_are_dropped_not_rendered(box):
    """A hallucinated box costs the box, not the whole detection."""
    result = parse_frame_analysis(json.dumps({"violations": [{"category": "logo", "bounding_box": box}]}))
    assert result.ok and result.detection_count == 1
    assert result.detections[0].bounding_box is None


def test_valid_box_is_preserved():
    assert BoundingBox.parse([0, 0, 1000, 1000]) is not None
    assert BoundingBox.parse([10, 20, 30, 40]).as_list() == [10.0, 20.0, 30.0, 40.0]


@pytest.mark.parametrize("confidence,expected", [
    (0.0, 0.0), (0.5, 0.5), (1.0, 1.0), (91, 0.91), (100, 1.0),
    ("high", None), ("0.9", None), (-0.5, None), (150, None), (None, None), (True, None),
])
def test_confidence_is_only_kept_when_meaningful(confidence, expected):
    """A fabricated default is worse than an absent value."""
    got = parse_frame_analysis(
        json.dumps({"violations": [{"category": "x", "confidence": confidence}]})
    ).detections[0].confidence
    assert got is None if expected is None else got == pytest.approx(expected)


def test_entry_without_a_category_is_discarded_and_counted():
    result = parse_frame_analysis(json.dumps({"violations": [{"description": "no subject"}, {"category": "ok"}]}))
    assert result.detection_count == 1 and result.discarded_entries == 1


def test_unknown_risk_level_becomes_none_not_a_guess():
    result = parse_frame_analysis(json.dumps({"violations": [{"category": "x", "risk_level": "catastrophic"}]}))
    assert result.detections[0].risk_level is None


def test_box_2d_alias_is_accepted_on_input():
    result = parse_frame_analysis(json.dumps({"violations": [{"category": "x", "box_2d": [1, 2, 3, 4]}]}))
    assert result.detections[0].bounding_box == [1.0, 2.0, 3.0, 4.0]


def test_oversized_text_is_truncated_not_stored_whole():
    result = parse_frame_analysis(json.dumps({"scene_description": "x" * 99999, "violations": []}))
    assert len(result.scene_description) <= 4000


def test_a_flood_of_findings_is_capped_and_counted():
    violations = [{"category": "x"} for _ in range(MAX_DETECTIONS_PER_FRAME + 7)]
    result = parse_frame_analysis(json.dumps({"violations": violations}))
    assert result.detection_count == MAX_DETECTIONS_PER_FRAME and result.discarded_entries == 7


@pytest.mark.parametrize("label,key", [
    ("Competitor Logo", "competitor_branding"), ("unsafe items", "unsafe_content"),
    ("PROFANITY", "offensive_text"), ("prohibited-activity", "prohibited_activity"),
    ("weather", "other"), ("", "other"),
])
def test_categories_map_onto_the_baseline_policy_or_other(label, key):
    assert category_key(label) == key


def test_extract_json_object_prefers_an_analysis_shaped_object():
    assert extract_json_object('{"other":1} {"violations":[],"scene_description":"x"}')["scene_description"] == "x"


def test_extract_json_object_raises_on_nothing_usable():
    with pytest.raises(AnalysisParseError):
        extract_json_object("plain prose with no braces")


def test_detection_model_rejects_an_empty_category():
    assert Detection.parse({"category": "   "}) is None
    assert Detection.parse({"category": None}) is None
    assert Detection.parse("not a dict") is None


def test_frame_analysis_failure_helper_is_not_ok():
    result = failed_analysis("ThrottlingException")
    assert result.ok is False and result.detection_count == 0
    assert isinstance(result, FrameAnalysis)

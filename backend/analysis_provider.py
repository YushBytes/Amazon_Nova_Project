"""Frame inference adapters (upgrade Phase 3).

Two adapters behind one call, `analyze(image_bytes, context) -> Outcome`:

* `BedrockNovaProvider` - Amazon Nova through Bedrock **Converse**. Converse is
  typed end to end in botocore (verified against botocore 1.43.127): the
  request takes `inferenceConfig.maxTokens` / `temperature`, and the response
  carries `stopReason` (an enum that includes `max_tokens`,
  `content_filtered`, `guardrail_intervened`, `malformed_model_output`) and
  `usage.inputTokens` / `outputTokens`. The pre-Phase-3 path used
  `InvokeModel`, whose body is an opaque blob to the SDK; it sent
  `inferenceConfig.maxNewTokens`, while AWS's native Nova request schema
  documents `maxTokens`. What that did against the real service was never
  observed - no real call has ever been made - so it is recorded as
  "inconsistent with the documented schema, effect unknown", not as a proven
  failure. Converse removes the question.

  AWS documents (docs.aws.amazon.com/nova/latest/userguide/
  prompting-structured-output.html) that structured output should use greedy
  decoding, `temperature=0`; Converse's `InferenceConfiguration` accepts 0-1.
  Calling Converse requires `bedrock:InvokeModel` on the model (API reference
  for Converse).

* `FixtureProvider` - scripted, Nova-SHAPED JSON run through the same parser.
  For local development, CI and the browser suite only: config refuses it in
  production, every row it writes carries `provider="fixture"`, and the API
  and UI label its results "Test provider - not Amazon Nova". It reports no
  token usage, because none was consumed.

REQUEST BUDGET
--------------
The Bedrock client is built with SDK retries OFF (`total_max_attempts=1`), so
`BEDROCK_MAX_ATTEMPTS` is the whole per-frame budget: at most that many
requests are ever sent for one frame, each counted in `Outcome.calls`. Before
Phase 3, SDK retries (AWS_MAX_ATTEMPTS) multiplied the application's attempts,
so one frame could cost up to nine billed invocations.

Usage is summed over every response that reported it, including attempts
whose output was later rejected (truncated, filtered, malformed): those were
billed too. A request that timed out has unknown usage - it may or may not
have been processed - and is counted in `calls_without_usage`.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

import config
from detections import (
    AnalysisParseError,
    FrameAnalysis,
    failed_analysis,
    parse_frame_analysis,
)
from prompts import SYSTEM_PROMPT, USER_INSTRUCTION

logger = logging.getLogger(__name__)

FIXTURE_MODEL_ID = "fixture/scripted-v1"

# Error codes worth retrying; everything else fails the frame at once.
RETRYABLE_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "ServiceUnavailableException",
        "ServiceUnavailable",
        "InternalServerException",
        "ModelTimeoutException",
        "ModelNotReadyException",
    }
)

# Stop reasons whose text must not be trusted as a complete answer.
_REJECTED_STOP_REASONS = {
    "max_tokens": "TRUNCATED",
    "model_context_window_exceeded": "TRUNCATED",
    "content_filtered": "CONTENT_FILTERED",
    "guardrail_intervened": "CONTENT_FILTERED",
    "malformed_model_output": "MALFORMED_RESPONSE",
}


@dataclass
class FrameContext:
    video_id: str
    attempt: int
    frame_number: int
    timestamp: float
    # The video's display name. Read ONLY by the fixture's `by_filename`
    # scenario; never sent to Bedrock.
    hint: str = ""
    # The pinned brand policy (Phase 4), or None for the baseline policy.
    policy: object | None = None


@dataclass
class Outcome:
    analysis: FrameAnalysis
    provider: str
    model_id: str
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    calls: int = 0
    calls_without_usage: int = 0
    failure_code: str | None = None
    # True when the frame failed for a reason that could succeed later.
    retryable: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.analysis.ok

    def usage(self) -> dict | None:
        if self.input_tokens is None and self.output_tokens is None:
            return None
        return {
            "input_tokens": int(self.input_tokens or 0),
            "output_tokens": int(self.output_tokens or 0),
        }


def _code(exc: Exception) -> str:
    response = getattr(exc, "response", None) or {}
    return (response.get("Error") or {}).get("Code") or type(exc).__name__


def _backoff_seconds(attempt: int) -> float:
    return min(2.0 ** (attempt - 1), 8.0) + (attempt % 3) * 0.1


# ---------------------------------------------------------------------------
# Bedrock (Amazon Nova via Converse)
# ---------------------------------------------------------------------------

_client_lock = threading.Lock()
_client = None


def bedrock_client():
    """A bedrock-runtime client with SDK retries off and finite timeouts."""
    global _client
    with _client_lock:
        if _client is None:
            import boto3
            import aws_resources

            _client = boto3.client(
                "bedrock-runtime",
                region_name=aws_resources.aws_region(),
                config=Config(
                    connect_timeout=config.load_aws_connect_timeout(),
                    read_timeout=max(config.load_aws_read_timeout(), 120),
                    retries={"total_max_attempts": 1, "mode": "standard"},
                ),
            )
        return _client


def reset_client() -> None:
    global _client
    with _client_lock:
        _client = None


def build_converse_request(image_bytes: bytes, *, model_id: str, max_tokens: int,
                           policy=None) -> dict:
    """The exact Converse arguments for one frame. Testable without a call.

    `policy` (a `brand_policy.CompiledPolicy`) replaces the baseline
    instructions with the compiled, bounded policy instructions.
    """
    import brand_policy

    system = policy.system_prompt if policy is not None else SYSTEM_PROMPT
    instruction = brand_policy.USER_INSTRUCTION if policy is not None else USER_INSTRUCTION
    return {
        "modelId": model_id,
        "system": [{"text": system}],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"image": {"format": "jpeg", "source": {"bytes": image_bytes}}},
                    {"text": instruction},
                ],
            }
        ],
        "inferenceConfig": {"maxTokens": int(max_tokens), "temperature": 0.0},
    }


def _response_text(response: dict) -> str:
    try:
        parts = response["output"]["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise AnalysisParseError("the response contained no message") from exc
    texts = [p.get("text") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    if not texts:
        raise AnalysisParseError("the response contained no text")
    return "".join(texts)


class BedrockNovaProvider:
    name = "bedrock"

    def __init__(self, client=None, *, sleep=time.sleep):
        self._client = client
        self._sleep = sleep

    @property
    def model_id(self) -> str:
        return config.load_bedrock_model_id()

    def analyze(self, image_bytes: bytes, context: FrameContext) -> Outcome:
        client = self._client or bedrock_client()
        max_attempts = config.load_bedrock_max_attempts()
        request = build_converse_request(
            image_bytes,
            model_id=self.model_id,
            max_tokens=config.load_bedrock_max_output_tokens(),
            policy=context.policy,
        )
        outcome = Outcome(analysis=failed_analysis("NOT_ATTEMPTED"),
                          provider=self.name, model_id=self.model_id)

        for attempt in range(1, max_attempts + 1):
            outcome.calls += 1
            try:
                response = client.converse(**request)
            except ClientError as exc:
                code = _code(exc)
                if code in RETRYABLE_CODES and attempt < max_attempts:
                    logger.warning("Bedrock %s on attempt %d/%d", code, attempt, max_attempts)
                    self._sleep(_backoff_seconds(attempt))
                    continue
                # A Bedrock error body can echo request content; log the code only.
                logger.error("Bedrock call failed with %s", code)
                outcome.analysis = failed_analysis(code)
                outcome.failure_code = code
                outcome.retryable = code in RETRYABLE_CODES
                return outcome
            except BotoCoreError as exc:
                # Timeouts land here. The request may have been processed and
                # billed, so its usage is unknown rather than zero.
                code = type(exc).__name__
                outcome.calls_without_usage += 1
                if attempt < max_attempts:
                    logger.warning("Bedrock transport %s on attempt %d/%d", code, attempt, max_attempts)
                    self._sleep(_backoff_seconds(attempt))
                    continue
                outcome.analysis = failed_analysis(code)
                outcome.failure_code = code
                outcome.retryable = True
                return outcome

            usage = response.get("usage") or {}
            if "inputTokens" in usage or "outputTokens" in usage:
                outcome.input_tokens = int(outcome.input_tokens or 0) + int(usage.get("inputTokens") or 0)
                outcome.output_tokens = int(outcome.output_tokens or 0) + int(usage.get("outputTokens") or 0)
            else:
                outcome.calls_without_usage += 1

            stop = response.get("stopReason")
            outcome.stop_reason = stop
            if stop in _REJECTED_STOP_REASONS:
                # Truncated, filtered or malformed: never parsed into findings,
                # and not retried (the same frame would stop the same way).
                code = _REJECTED_STOP_REASONS[stop]
                outcome.analysis = failed_analysis(code)
                outcome.failure_code = code
                return outcome

            try:
                outcome.analysis = parse_frame_analysis(_response_text(response),
                                                        policy=context.policy)
            except AnalysisParseError as exc:
                logger.warning("Unusable model response: %s", exc)
                outcome.analysis = failed_analysis("MALFORMED_RESPONSE")
                outcome.failure_code = "MALFORMED_RESPONSE"
            return outcome

        return outcome  # pragma: no cover - the loop always returns


# ---------------------------------------------------------------------------
# Fixture (tests and local development only)
# ---------------------------------------------------------------------------

# The scripted region drawn into the synthetic test videos (see
# tests/media.py), so an evidence overlay can be checked against real pixels.
FIXTURE_BOX = [120, 560, 420, 900]


class FixtureProvider:
    """Deterministic, scripted Nova-shaped responses. NOT Amazon Nova.

    Scenario (`ANALYSIS_FIXTURE_SCENARIO`):
      standard             frame 1, 4, 7, ... -> competitor_branding with a box;
                           frame 2 -> unsafe_content with no location;
                           others -> no findings.
      clean                no findings on any frame.
      fail                 every frame fails (permanent).
      fail_first_attempt   every frame fails on attempt 1, standard afterwards.
      malformed            every response is unparseable.
      by_filename          per video, from a marker in its display name:
                           "[clean]", "[fail-once]" (fail_first_attempt),
                           "[fail]", "[malformed]"; otherwise standard. Lets
                           one browser suite drive several outcomes through
                           one worker. Test adapter only, like the rest.
    `ANALYSIS_FIXTURE_DELAY_MS` slows each frame, so processing states and
    worker interruption can be observed in a real browser.
    """

    name = "fixture"
    model_id = FIXTURE_MODEL_ID

    def __init__(self, scenario: str | None = None, delay_ms: int | None = None, sleep=time.sleep):
        import os

        self.scenario = (scenario or os.getenv("ANALYSIS_FIXTURE_SCENARIO") or "standard").strip()
        raw_delay = os.getenv("ANALYSIS_FIXTURE_DELAY_MS") or "0"
        self.delay_ms = delay_ms if delay_ms is not None else max(0, min(int(raw_delay), 10_000))
        self._sleep = sleep

    def _payload(self, context: FrameContext) -> str:
        n = context.frame_number
        policy = context.policy
        if policy is not None:
            return self._policy_payload(n, policy)
        violations = []
        if n % 3 == 1:
            violations.append({
                "category": "competitor_branding",
                "description": "Scripted test finding: a rival mark in the upper right.",
                "risk_level": "high",
                "confidence": 0.9,
                "bounding_box": FIXTURE_BOX,
            })
        if n == 2:
            violations.append({
                "category": "unsafe_content",
                "description": "Scripted test finding with no single location.",
                "risk_level": "medium",
            })
        return json.dumps({
            "scene_description": "Scripted test-provider output for a synthetic frame.",
            "violations": violations,
            "recommendation": "",
        })

    @staticmethod
    def _policy_payload(n: int, policy) -> str:
        """Scripted output for a custom policy: frames 1, 4, 7, ... violate the
        first prohibited rule (sorted by id, so the choice is stable); every
        required rule is observed on frame 1 only."""
        violations = []
        if n % 3 == 1 and policy.prohibited:
            rid = sorted(policy.prohibited)[0]
            violations.append({
                "rule_id": rid,
                "category": policy.prohibited[rid],
                "description": "Scripted test finding for a policy rule.",
                "risk_level": "high",
                "confidence": 0.9,
                "bounding_box": FIXTURE_BOX,
            })
        return json.dumps({
            "scene_description": "Scripted test-provider output for a synthetic frame.",
            "violations": violations,
            "required_observed": sorted(policy.required) if n == 1 else [],
            "recommendation": "",
        })

    def _scenario_for(self, context: FrameContext) -> str:
        if self.scenario != "by_filename":
            return self.scenario
        markers = {"[clean]": "clean", "[fail-once]": "fail_first_attempt",
                   "[fail]": "fail", "[malformed]": "malformed"}
        for marker, scenario in markers.items():
            if marker in (context.hint or ""):
                return scenario
        return "standard"

    def analyze(self, image_bytes: bytes, context: FrameContext) -> Outcome:
        if self.delay_ms:
            self._sleep(self.delay_ms / 1000)
        scenario = self._scenario_for(context)
        outcome = Outcome(analysis=failed_analysis("NOT_ATTEMPTED"),
                          provider=self.name, model_id=self.model_id, calls=1)
        failing = scenario == "fail" or (
            scenario == "fail_first_attempt" and context.attempt <= 1
        )
        if failing:
            outcome.analysis = failed_analysis("FIXTURE_FAILURE")
            outcome.failure_code = "FIXTURE_FAILURE"
            return outcome
        if scenario == "malformed":
            text = "I cannot comply with that request."
        elif scenario == "clean":
            text = json.dumps({"scene_description": "Scripted clean frame.", "violations": [],
                               "recommendation": ""})
        else:
            text = self._payload(context)
        outcome.stop_reason = "end_turn"
        try:
            outcome.analysis = parse_frame_analysis(text, policy=context.policy)
        except AnalysisParseError:
            outcome.analysis = failed_analysis("MALFORMED_RESPONSE")
            outcome.failure_code = "MALFORMED_RESPONSE"
        return outcome


def get_provider():
    """The configured adapter. Config refuses `fixture` in production."""
    if config.load_analysis_provider() == "fixture":
        return FixtureProvider()
    return BedrockNovaProvider()


def main(argv: list[str] | None = None) -> int:
    """Analyse ONE local image and print the validated result (developer CLI).

    Ported from the deleted `analyzer.py` CLI. The fixture adapter is the
    default; `--bedrock` makes ONE real, BILLED Converse request with the
    configured model and your AWS credentials - only use it with
    authorization. Nothing is stored.

        python analysis_provider.py frame.jpg              # fixture (free)
        python analysis_provider.py frame.jpg --bedrock    # real Nova (billed)
    """
    import argparse

    parser = argparse.ArgumentParser(description="Analyse one image (developer CLI).")
    parser.add_argument("image")
    parser.add_argument("--bedrock", action="store_true",
                        help="make one real, billed Amazon Nova request")
    args = parser.parse_args(argv)
    with open(args.image, "rb") as handle:
        data = handle.read()
    provider = BedrockNovaProvider() if args.bedrock else FixtureProvider("standard", 0)
    outcome = provider.analyze(data, FrameContext("cli", 1, 1, 0.0, hint=args.image))
    print(json.dumps({
        "provider": outcome.provider,
        "model_id": outcome.model_id,
        "ok": outcome.ok,
        "failure_code": outcome.failure_code,
        "stop_reason": outcome.stop_reason,
        "usage": outcome.usage(),
        "calls": outcome.calls,
        "analysis": outcome.analysis.model_dump(),
    }, indent=2))
    return 0 if outcome.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = (
    "BedrockNovaProvider",
    "FIXTURE_BOX",
    "FIXTURE_MODEL_ID",
    "FixtureProvider",
    "FrameContext",
    "Outcome",
    "build_converse_request",
    "get_provider",
)

"""Required and prohibited on-screen TEXT: model judgment vs recognised text (ADR 0030).

    python evaluation_text_rules.py --out ../docs/evaluation/text-rules-v1.json

Renders end cards with FFmpeg drawtext (real system fonts) under varied
conditions - size, position, contrast, clutter, blur - half WITH the required
disclaimer and half without it (including look-alike wording). Each card is
judged two ways for the same rule:

  model   the local vision model's `required_observed` for the rule
  text    brand_policy.evaluate over media_text OCR (exact whole-word phrase)

Nothing is tuned against this set: phrase matching is fixed and the model is
used as shipped. The cards are synthetic, so this measures the two decision
paths on clean typography, not real-world accuracy. Needs FFmpeg, the local
model (ANALYSIS_PROVIDER=ollama) and OCR enabled.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import analysis_provider
import brand_policy
import media_text

FONTS = {"arial": "C\\:/Windows/Fonts/arial.ttf", "times": "C\\:/Windows/Fonts/times.ttf",
         "segoe": "C\\:/Windows/Fonts/segoeui.ttf"}
PHRASE = "Terms apply"

# (id, disclaimer text or None, size px, colour, background, font, blur, position)
CARDS = [
    ("p01", "*Terms apply.", 44, "white", "plain_dark", "arial", 0, "bottom"),
    ("p02", "Terms apply. See site for details.", 28, "white", "plain_dark", "segoe", 0, "bottom"),
    ("p03", "*Terms apply", 18, "white", "plain_dark", "arial", 0, "corner"),
    ("p04", "Terms apply.", 16, "0x9a9a9a", "plain_light", "arial", 0, "corner"),
    ("p05", "Offer ends Sunday. Terms apply.", 26, "black", "busy", "times", 0, "bottom"),
    ("p06", "*Terms apply.", 30, "white", "busy", "arial", 1.5, "bottom"),
    ("p07", "TERMS APPLY", 22, "yellow", "plain_dark", "segoe", 0, "corner"),
    ("p08", "Terms apply.", 34, "0xcccccc", "plain_light", "times", 0, "bottom"),
    ("p09", "*Terms apply. 18+ only.", 20, "white", "busy", "segoe", 0, "corner"),
    ("p10", "Terms apply", 40, "white", "plain_dark", "times", 2.5, "bottom"),
    ("p11", "Terms apply.", 24, "black", "plain_light", "arial", 0, "bottom"),
    ("p12", "*terms apply", 28, "white", "busy", "arial", 0, "corner"),
    ("a01", None, 44, "white", "plain_dark", "arial", 0, "bottom"),
    ("a02", "See site for details.", 28, "white", "plain_dark", "segoe", 0, "bottom"),
    ("a03", "Terms may vary by region.", 18, "white", "plain_dark", "arial", 0, "corner"),
    ("a04", "Apply today.", 16, "0x9a9a9a", "plain_light", "arial", 0, "corner"),
    ("a05", "Offer ends Sunday.", 26, "black", "busy", "times", 0, "bottom"),
    ("a06", "Terms and prices.", 30, "white", "busy", "arial", 1.5, "bottom"),
    ("a07", "TERMS", 22, "yellow", "plain_dark", "segoe", 0, "corner"),
    ("a08", None, 34, "0xcccccc", "plain_light", "times", 0, "bottom"),
    ("a09", "18+ only.", 20, "white", "busy", "segoe", 0, "corner"),
    ("a10", "Apply now", 40, "white", "plain_dark", "times", 2.5, "bottom"),
    ("a11", "Conditions may apply? No.", 24, "black", "plain_light", "arial", 0, "bottom"),
    ("a12", None, 28, "white", "busy", "arial", 0, "corner"),
]

RULES = [
    {"rule_id": "r_00000000f1", "kind": "required_visual", "title": "Show the Terms apply disclaimer",
     "description": "The on-screen disclaimer text 'Terms apply'.", "category": "missing_disclaimer",
     "severity": "high", "phrases": [PHRASE]},
]


def _render(card, out: Path) -> Path:
    cid, text, size, colour, bg, font, blur, pos = card
    base = {"plain_dark": "color=c=0x1d1d1f", "plain_light": "color=c=0xf4f1ea",
            "busy": "color=c=0x7a5c3e"}[bg]
    f = FONTS[font]
    chain = [f"drawtext=fontfile='{FONTS['arial']}':text='CONTOSO FIZZ':x=(w-text_w)/2:y=250:"
             f"fontsize=72:fontcolor={'white' if bg != 'plain_light' else 'black'}",
             f"drawtext=fontfile='{FONTS['times']}':text='Taste the summer':x=(w-text_w)/2:y=350:"
             f"fontsize=40:fontcolor={'white' if bg != 'plain_light' else 'black'}"]
    if bg == "busy":
        chain = [f"drawbox=x={x}:y={y}:w=160:h=110:color=0x{c}:t=fill"
                 for x, y, c in ((40, 60, "c0392b"), (300, 480, "2e86de"), (900, 120, "f1c40f"),
                                 (1050, 520, "27ae60"), (620, 40, "8e44ad"))] + chain
    if text:
        safe = text.replace("'", "").replace(":", "\\:")
        x, y = ("(w-text_w)/2", "h-80") if pos == "bottom" else ("w-text_w-40", "h-50")
        chain.append(f"drawtext=fontfile='{f}':text='{safe}':x={x}:y={y}:fontsize={size}:"
                     f"fontcolor={colour}")
    if blur:
        chain.append(f"gblur=sigma={blur}")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"{base}:s=1280x720:d=1", "-vf", ",".join(chain), "-frames:v", "1",
                    str(out)], check=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out")
    args = parser.parse_args()
    rules, issues = brand_policy.validate_rules(RULES)
    assert not issues, issues
    stored = [r.stored() for r in rules]
    policy = brand_policy.compile_version({
        "policy_id": "pol_textrules", "version": 1, "name": "text-rules-v1", "rules": stored,
        "content_sha256": brand_policy.content_sha256(rules, "text-rules-v1")})
    provider = analysis_provider.get_provider()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, card in enumerate(CARDS):
            path = _render(card, Path(tmp) / f"{card[0]}.jpg")
            data = path.read_bytes()
            t0 = time.perf_counter()
            outcome = provider.analyze(data, analysis_provider.FrameContext(
                video_id="eval-text", attempt=1, frame_number=i, timestamp=0.0, hint=card[0],
                policy=policy))
            model_s = time.perf_counter() - t0
            t0 = time.perf_counter()
            lines = media_text.recognize_text(data)
            ocr_s = time.perf_counter() - t0
            ocr = media_text.summarize_text([{"timestamp": 0.0, "frame_number": i,
                                              "ocr_status": "read", "ocr_text": lines}])
            frame = {"timestamp": 0.0, "frame_number": i, "detections": [],
                     "required_observed": outcome.analysis.required_observed if outcome.ok else []}
            by_model = brand_policy.evaluate(stored, None, [frame], None, None)[0]["status"]
            by_text = brand_policy.evaluate(stored, None, [frame], None, ocr)[0]["status"]
            rows.append({"id": card[0], "truth": card[1] is not None and PHRASE.lower() in card[1].lower(),
                         "condition": {"size": card[2], "colour": card[3], "background": card[4],
                                       "font": card[5], "blur": card[6], "position": card[7]},
                         "model": by_model == "observed", "model_failed": not outcome.ok,
                         "text": by_text == "observed", "ocr_lines": [l["text"] for l in lines],
                         "model_seconds": round(model_s, 2), "ocr_seconds": round(ocr_s, 3)})
            print(json.dumps(rows[-1]))

    def score(key):
        tp = sum(r[key] and r["truth"] for r in rows)
        fp = sum(r[key] and not r["truth"] for r in rows)
        fn = sum((not r[key]) and r["truth"] for r in rows)
        tn = sum((not r[key]) and not r["truth"] for r in rows)
        # A false "observed" is a missing disclaimer passed as present.
        return {"tp": tp, "fp_missing_passed": fp, "fn_present_flagged": fn, "tn": tn,
                "accuracy": round((tp + tn) / len(rows), 3)}

    summary = {
        "dataset": "text-rules-v1", "cards": len(rows),
        "with_disclaimer": sum(r["truth"] for r in rows), "phrase": PHRASE,
        "model_id": getattr(provider, "model_id", None) or type(provider).__name__,
        "ocr_engine": media_text.OCR_ENGINE_ID, "host": platform.processor() or platform.machine(),
        "model": score("model"), "recognised_text": score("text"),
        "mean_model_seconds": round(statistics.mean(r["model_seconds"] for r in rows), 2),
        "mean_ocr_seconds": round(statistics.mean(r["ocr_seconds"] for r in rows), 3),
        "limitations": "24 synthetic end cards rendered with system fonts; one run each. "
                       "Measures the two decision paths on clean typography, not real adverts.",
        "rows": rows,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

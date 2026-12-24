"""Brand findings on held-out photographs: raw vs reviewable issues (ADR 0030).

    python evaluation_brand_check.py IMAGES_DIR --manifest evaluation/real-v2.json \
        --out ../docs/evaluation/real-v2-brand-check.jsonl

Runs the SHIPPED local analysis (text recognition, prompt, second look, text
evidence: the same steps as pipeline.py) on each image against the manifest's
policy, then scores image-level presence of the brand rule:

  raw     any detection attributed to the rule (what reviewers saw before)
  issues  issues.build: an issue that is NOT set aside (allowed name read)

Ambiguous images are analysed but not scored. Each image is one row in the
JSONL output, so a run can be inspected line by line. Needs the local model
(ANALYSIS_PROVIDER=ollama); never billed.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

import analysis_provider
import brand_policy
import issues as issue_model
import media_text
import pipeline
import text_evidence


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def score(rows: list[dict], key: str) -> dict:
    scored = [r for r in rows if r["label"] != "ambiguous" and not r["failed"]]
    tp = sum(r[key] and r["label"] == "prohibited_brand" for r in scored)
    fp = sum(r[key] and r["label"] == "no_prohibited_brand" for r in scored)
    fn = sum((not r[key]) and r["label"] == "prohibited_brand" for r in scored)
    out = {"tp": tp, "fp": fp, "fn": fn,
           "precision": round(tp / (tp + fp), 3) if tp + fp else None,
           "recall": round(tp / (tp + fn), 3) if tp + fn else None,
           "precision_ci95": wilson(tp, tp + fp), "recall_ci95": wilson(tp, tp + fn)}
    p, r = out["precision"], out["recall"]
    out["f1"] = round(2 * p * r / (p + r), 3) if p and r else None
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("images")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    rules, problems = brand_policy.validate_rules(manifest["policy"])
    if problems:
        raise SystemExit(f"invalid policy: {problems[0].message}")
    stored = [r.stored() for r in rules]
    policy = brand_policy.compile_version({
        "policy_id": f"pol_{manifest['version']}", "version": 1, "name": manifest["version"],
        "rules": stored, "content_sha256": brand_policy.content_sha256(rules, manifest["version"])})
    summary_policy = {"rules": stored, "rule_checks": []}
    rule_id = stored[0]["rule_id"]
    provider = analysis_provider.get_provider()
    out = open(args.out, "w", encoding="utf-8") if args.out else None
    rows = []
    for n, image in enumerate(manifest["images"]):
        path = Path(args.images) / f"{image['id']}.jpg"
        data = path.read_bytes()
        t0 = time.perf_counter()
        lines = media_text.recognize_text(data)
        outcome = provider.analyze(data, analysis_provider.FrameContext(
            video_id=f"eval-{image['id']}", attempt=1, frame_number=0, timestamp=0.0,
            hint=image["id"], policy=policy, screen_text=tuple(lines)))
        seconds = time.perf_counter() - t0
        dets = text_evidence.apply([pipeline._detection_doc(d) for d in outcome.analysis.detections],
                                   lines, policy.text_rules) if outcome.ok else []
        frame = {"frame_number": 0, "timestamp": 0.0, "detections": dets, "ocr_text": lines}
        built = issue_model.build([frame], summary_policy)
        brand = [d for d in dets if d.get("rule_id") == rule_id]
        row = {"id": image["id"], "label": image["label"], "failed": not outcome.ok,
               "raw": bool(brand),
               "issues": any(i["rule_id"] == rule_id for i in built["issues"]),
               "set_aside": any(i["rule_id"] == rule_id for i in built["set_aside"]),
               "certainty": [i["certainty"] for i in built["issues"] + built["set_aside"]
                             if i["rule_id"] == rule_id],
               "reads": [(d.get("second_look") or {}).get("read") for d in brand],
               "other_findings": [d["category_key"] for d in dets if d.get("rule_id") != rule_id],
               "seconds": round(seconds, 2)}
        rows.append(row)
        print(f"{n + 1}/{len(manifest['images'])}", json.dumps(row), flush=True)
        if out:
            out.write(json.dumps(row) + "\n")
            out.flush()
    summary = {
        "dataset": manifest["version"], "model_id": getattr(provider, "model_id", None),
        "scored": sum(r["label"] != "ambiguous" for r in rows),
        "ambiguous_not_scored": sum(r["label"] == "ambiguous" for r in rows),
        "failed": sum(r["failed"] for r in rows),
        "raw": score(rows, "raw"), "issues": score(rows, "issues"),
        "mean_seconds": round(statistics.mean(r["seconds"] for r in rows), 2),
        "p95_seconds": round(sorted(r["seconds"] for r in rows)[int(0.95 * (len(rows) - 1))], 2),
    }
    if out:
        out.write(json.dumps({"summary": summary}) + "\n")
        out.close()
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

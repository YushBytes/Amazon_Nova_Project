"""Detection vs localization on a scene dataset (ADR 0024 addendum).

    python evaluation_localization.py --part 0 --parts 2 --out run.jsonl [--old-prompt] [--edge 640]
    python evaluation_localization.py --score run.jsonl

The Phase 9 matcher needs IoU >= 0.3, so a correct finding with a tight
box counts as one false positive AND one false negative. This tool keeps
the two questions apart:

* **semantic detection**, per frame and category: did the model report a
  finding of the truth's category when one is visible (TP/FN), or report
  one when none is (FP)? Boxes are ignored.
* **localization**, for each detected truth: the best IoU among same-
  category boxes, and whether the box contains the truth's centre.

It records raw predictions as JSON lines, so a run can be split into
parts (bounded tool time and memory) and scored later.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent


def run(part: int, parts: int, out: Path, old_prompt: bool, edge: int | None, dataset: Path) -> None:
    import os

    if edge:
        os.environ["LOCAL_VISION_MAX_EDGE"] = str(edge)
    import analysis_provider
    import brand_policy
    import evaluation
    import extractor

    if old_prompt:  # the ADR 0021 wording, for an A/B on the same frames
        rules = list(analysis_provider._BOX_RULES)
        rules[0] = (rules[0][0], "bbox_2d is [x1, y1, x2, y2]: the top-left and bottom-right "
                    "corners of\n   the region, normalized to 0-1000.")
        analysis_provider._BOX_RULES = tuple(rules)
    data, _ = evaluation.load_dataset(dataset)
    rules, _ = brand_policy.validate_rules(data.policy)
    policy = brand_policy.compile_version({
        "policy_id": "pol_loc", "version": 1, "rules": [r.stored() for r in rules],
        "content_sha256": brand_policy.content_sha256(rules, data.version)})
    clips = [c for c in data.clips if c.split == "test"][part::parts]
    provider = analysis_provider.OllamaProvider()
    with tempfile.TemporaryDirectory() as tmp, out.open("a", encoding="utf-8") as sink:
        for clip in clips:
            path = evaluation.render_scene_clip(clip, data.frame_size, Path(tmp) / f"{clip.id}.mp4")
            frames, _ = extractor.extract_frames(str(path), str(Path(tmp) / clip.id),
                                                 duration_seconds=clip.seconds)
            for frame in frames:
                started = time.perf_counter()
                outcome = provider.analyze(Path(frame.path).read_bytes(), analysis_provider.FrameContext(
                    f"loc-{clip.id}", 1, frame.frame_number, frame.timestamp, policy=policy))
                truths = [{"category": o.category, "box": o.box} for o in clip.objects
                          if o.start <= frame.timestamp <= o.end]
                preds = [{"category": d.category_key, "box": d.bounding_box}
                         for d in outcome.analysis.detections] if outcome.ok else None
                sink.write(json.dumps({"clip": clip.id, "t": frame.timestamp, "truths": truths,
                                       "preds": preds, "seconds": round(time.perf_counter() - started, 2),
                                       "edge": edge or 896, "old_prompt": old_prompt}) + "\n")
                sink.flush()


def run_images(manifest: Path, image_dir: Path, out: Path) -> None:
    """Real photographs (real-v1): one frame each, scored the same way."""
    import hashlib

    import analysis_provider
    import brand_policy

    data = json.loads(manifest.read_text(encoding="utf-8"))
    rules, issues = brand_policy.validate_rules(data["policy"])
    assert not issues, issues
    policy = brand_policy.compile_version({
        "policy_id": "pol_real", "version": 1, "rules": [r.stored() for r in rules],
        "content_sha256": brand_policy.content_sha256(rules, data["version"])})
    provider = analysis_provider.OllamaProvider()
    with out.open("a", encoding="utf-8") as sink:
        for image in data["images"]:
            raw = (image_dir / f"{image['id']}.jpg").read_bytes()
            if hashlib.sha256(raw).hexdigest() != image["sha256"]:
                raise SystemExit(f"{image['id']}: not the labelled file (run scripts/fetch_eval_images.py)")
            started = time.perf_counter()
            outcome = provider.analyze(raw, analysis_provider.FrameContext(
                f"real-{image['id']}", 1, 1, 0.0, policy=policy))
            preds = [{"category": d.category_key, "box": d.bounding_box, "second_look": d.second_look}
                     for d in outcome.analysis.detections] if outcome.ok else None
            sink.write(json.dumps({"clip": image["id"], "t": 0.0, "truths": image["objects"],
                                   "preds": preds, "seconds": round(time.perf_counter() - started, 2),
                                   "failure": outcome.failure_code}) + chr(10))
            sink.flush()


def score(path: Path) -> dict:
    import evaluation

    tp = fp = fn = failed = 0
    ious, centred, seconds = [], [], []
    # Second look (crop re-reading): confirmed / looked, split by whether the
    # finding's category is really present in the frame.
    look = {"real": [0, 0], "spurious": [0, 0]}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        seconds.append(row["seconds"])
        if row["preds"] is None:
            failed += 1
            continue
        truth_cats = {t["category"] for t in row["truths"]}
        pred_cats = {p["category"] for p in row["preds"]}
        tp += len(truth_cats & pred_cats)
        fn += len(truth_cats - pred_cats)
        fp += len(pred_cats - truth_cats)
        for p in row["preds"]:
            if p.get("second_look"):
                bucket = look["real" if p["category"] in truth_cats else "spurious"]
                bucket[0] += bool(p["second_look"]["matches"])
                bucket[1] += 1
        for truth in row["truths"]:
            boxes = [p["box"] for p in row["preds"] if p["category"] == truth["category"] and p["box"]]
            if not boxes:
                continue
            best = max(boxes, key=lambda b: evaluation.iou(b, truth["box"]))
            ious.append(evaluation.iou(best, truth["box"]))
            cy, cx = (truth["box"][0] + truth["box"][2]) / 2, (truth["box"][1] + truth["box"][3]) / 2
            centred.append(best[0] <= cy <= best[2] and best[1] <= cx <= best[3])
    def r(a, b):
        return round(a / b, 3) if b else None
    return {"frames": len(seconds), "failed": failed,
            "semantic": {"tp": tp, "fp": fp, "fn": fn, "precision": r(tp, tp + fp),
                         "recall": r(tp, tp + fn), "f1": r(2 * tp, 2 * tp + fp + fn)},
            "localization": {"boxes": len(ious),
                             "mean_iou": round(statistics.mean(ious), 3) if ious else None,
                             "median_iou": round(statistics.median(ious), 3) if ious else None,
                             "iou_ge_0_3": r(sum(i >= 0.3 for i in ious), len(ious)),
                             "iou_ge_0_5": r(sum(i >= 0.5 for i in ious), len(ious)),
                             "contains_centre": r(sum(centred), len(centred))},
            "second_look": {k: f"{c}/{n} confirmed" for k, (c, n) in look.items()},
            "latency": {"mean_seconds": round(statistics.mean(seconds), 2),
                        "p95_seconds": round(sorted(seconds)[int(0.95 * (len(seconds) - 1))], 2)}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--parts", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--old-prompt", action="store_true")
    parser.add_argument("--edge", type=int)
    parser.add_argument("--dataset", type=Path, default=HERE / "evaluation" / "dataset-v2.json")
    parser.add_argument("--score", type=Path)
    parser.add_argument("--images", type=Path, help="a real-v1 style manifest")
    parser.add_argument("--image-dir", type=Path, default=Path.home() / "novaflow-eval-images")
    args = parser.parse_args()
    if args.images:
        run_images(args.images, args.image_dir, args.out)
        return 0
    if args.score:
        print(json.dumps(score(args.score), indent=1))
        return 0
    run(args.part, args.parts, args.out, args.old_prompt, args.edge, args.dataset)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

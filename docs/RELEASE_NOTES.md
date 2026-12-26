# NovaFlow v1.0.0: portfolio release (draft)

**Not tagged or published.** Both need the owner's approval, and so does the
licence ([steps](LICENSING_AND_VERSIONING.md#release-steps-after-approval)).

NovaFlow checks a video advert against a brand's own rules with AI models that
run on your computer, shows the evidence for each issue, applies the correction
a person approves, and analyses the new video again.

[Project page](https://yushbytes.github.io/Amazon_Nova_Project/) ·
[Try me](https://yushbytes.github.io/Amazon_Nova_Project/try.html) ·
[Install](../README.md#getting-started)

"1.0" means the local product is complete. It does not mean a hosted service:
the application runs on your own computer.

## What is included

- Private projects and versioned brand policies.
- Local analysis: Qwen 3.5 4B for frames, RapidOCR for text, Whisper for English
  speech. No per-video cost.
- Issues with a time range, region, severity, certainty and evidence.
- Guideline documents with cited passages.
- An assisted review that stops for approval.
- Blur, mask and cover corrections, fixed or following an object, always in a new
  video, followed by a second analysis.
- Reports that cannot be edited, for print or CSV.
- A one-command Docker setup, backup and restore, and health checks.

## Measured

Small sets, one laptop. [Method and known misses](quality/PRODUCT_QUALITY_REPORT.md).

- 12 of 12 violations found in 10 synthetic adverts, no false alarm; 11 count as
  unseen.
- One rival brand in 34 photographs: precision 0.86, recall 1.00.
- 15 of 16 correction verdicts right.
- 2,323 automated tests pass: 1,915 backend, 308 frontend, 60 and 40 in a
  browser. They use a scripted model and do not measure AI accuracy.

## Known limitations

- It assists a reviewer; it certifies nothing.
- A logo without readable text that shows for under a second can be missed, and
  look-alike products can be flagged.
- Slow on a laptop, one video at a time. English speech only.
- Corrections conceal with hard edges; they do not repaint.
- Amazon Nova, Amazon S3 and the AWS templates have never been run live.
- No email service. No screen-reader check by a person yet.
- One open advisory, Pillow CVE-2026-137940: no fix is published and the affected
  part is not used ([assessment](security/DEPENDENCY_SECURITY.md)).

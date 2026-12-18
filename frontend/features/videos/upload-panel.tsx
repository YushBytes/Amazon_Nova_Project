"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { FileVideo, Upload, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/states";
import { ApiError, describeError } from "@/lib/api/client";
import { uploadOrigin } from "@/lib/config/env";
import {
  VIDEO_LIMITS,
  cancelUpload,
  completeUpload,
  startUpload,
  uploadToStorage,
} from "@/lib/api/videos";
import { formatBytes } from "./format";
import { useApplyVideo } from "./queries";

type Phase =
  | { kind: "idle" }
  | { kind: "selected"; file: File }
  | { kind: "uploading"; file: File; sent: number; total: number; videoId: string }
  | { kind: "finalizing"; file: File; videoId: string }
  | { kind: "failed"; file: File; message: string; videoId?: string };

const ACCEPT = VIDEO_LIMITS.extensions.map((e) => `.${e}`).join(",");

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

/** A local check only, so an obviously wrong file never starts a request.
 * The server re-validates everything, including the actual bytes. */
export function localProblem(file: File): string | null {
  if (!VIDEO_LIMITS.extensions.includes(extensionOf(file.name) as never))
    return `“${file.name}” is not a supported video. Use ${VIDEO_LIMITS.extensions.join(", ").toUpperCase()}.`;
  if (file.size === 0) return "That file is empty.";
  return null;
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "upload_origin_mismatch")
      return "Uploads are not configured for this site (NEXT_PUBLIC_UPLOAD_ORIGIN). Nothing was sent.";
    if (error.code === "storage_refused" || error.kind === "network")
      return "The upload did not finish. Uploads cannot resume from where they stopped, so start it again.";
    if (error.status === 413)
      return error.detail ?? "That file is larger than this service accepts.";
  }
  return describeError(error, "The upload could not be completed.");
}

export function UploadPanel({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const inputId = useId();
  const router = useRouter();
  const apply = useApplyVideo();
  const busy = phase.kind === "uploading" || phase.kind === "finalizing";
  const file = phase.kind === "idle" ? null : phase.file;

  // The local preview plays the person's own file from memory; it is revoked
  // whenever the file changes or the panel closes.
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => {
    if (!preview) return;
    return () => URL.revokeObjectURL(preview);
  }, [preview]);

  // Leaving mid-upload loses the upload: say so before the browser leaves.
  useEffect(() => {
    if (!busy) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  // Unmounting (navigating away inside the app) aborts the transfer.
  useEffect(() => () => controller.current?.abort(), []);

  const choose = useCallback((picked: File | undefined) => {
    if (!picked) return;
    const issue = localProblem(picked);
    setProblem(issue);
    setPhase(issue ? { kind: "idle" } : { kind: "selected", file: picked });
  }, []);

  async function send(analyze: boolean) {
    if (!file) return;
    const abort = new AbortController();
    controller.current = abort;
    let videoId: string | undefined;
    try {
      const started = await startUpload(
        projectId,
        { filename: file.name, size_bytes: file.size },
        abort.signal,
      );
      videoId = started.video.video_id;
      setPhase({ kind: "uploading", file, sent: 0, total: file.size, videoId });
      await uploadToStorage(started.upload, file, {
        signal: abort.signal,
        onProgress: (sent, total) =>
          setPhase((current) =>
            current.kind === "uploading" ? { ...current, sent, total } : current,
          ),
      });
      setPhase({ kind: "finalizing", file, videoId });
      const done = await completeUpload(videoId, analyze);
      apply(done.video);
      router.push(`/projects/${projectId}/videos/${done.video.video_id}`);
    } catch (error) {
      if (error instanceof ApiError && error.kind === "aborted") {
        if (videoId) void cancelUpload(videoId).catch(() => undefined);
        setPhase({ kind: "selected", file });
        return;
      }
      // An unfinished upload is abandoned server-side; the sweep removes it.
      if (videoId) void cancelUpload(videoId).catch(() => undefined);
      setPhase({ kind: "failed", file, message: messageFor(error), videoId });
    } finally {
      controller.current = null;
    }
  }

  const percent =
    phase.kind === "uploading" && phase.total > 0
      ? Math.floor((phase.sent / phase.total) * 100)
      : 0;

  return (
    <section
      aria-labelledby="upload-heading"
      className="border-ink bg-raised flex flex-col gap-5 border p-5 md:p-6"
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h3 id="upload-heading" className="type-h3">
            Upload a video
          </h3>
          <p className="type-small text-ink-2">
            {VIDEO_LIMITS.extensions.join(", ").toUpperCase()}. The server’s limits apply (by
            default 60 seconds and 100 MB). The file goes straight to private storage, and NovaFlow
            checks it before anything is analysed.
          </p>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={onClose}
          disabled={busy}
          aria-label="Close upload"
        >
          <X aria-hidden="true" className="size-4" strokeWidth={1.5} />
        </Button>
      </div>

      {!uploadOrigin ? (
        <p role="alert" className="type-small border-warning text-ink-2 border-l-2 pl-3">
          Uploads are not configured for this site: NEXT_PUBLIC_UPLOAD_ORIGIN is not set, so the
          browser is not allowed to send files to storage.
        </p>
      ) : null}

      {phase.kind === "idle" || (phase.kind === "selected" && !busy) ? (
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            choose(event.dataTransfer.files[0]);
          }}
          className={`flex flex-col items-start gap-3 border border-dashed p-6 transition-colors duration-(--duration-micro) ${
            dragging ? "border-ink bg-sunken" : "border-control"
          }`}
        >
          <Upload aria-hidden="true" className="text-muted size-5" strokeWidth={1.5} />
          <p className="type-body text-ink-2">
            Drag a video here, or{" "}
            <label
              htmlFor={inputId}
              className="text-ink cursor-pointer underline underline-offset-4"
            >
              choose a file
            </label>
            .
          </p>
          <input
            id={inputId}
            type="file"
            accept={ACCEPT}
            className="sr-only"
            onChange={(event) => {
              choose(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
          {problem ? (
            <p role="alert" className="type-small text-danger">
              {problem}
            </p>
          ) : null}
        </div>
      ) : null}

      {file ? (
        <div className="grid gap-5 md:grid-cols-[minmax(0,16rem)_1fr]">
          <div className="bg-viewer aspect-video w-full">
            {preview ? (
              // A local preview of the person's own file; not uploaded from here.
              <video
                src={preview}
                className="size-full object-contain"
                muted
                playsInline
                controls
                aria-label={`Preview of ${file.name}`}
              />
            ) : null}
          </div>
          <div className="flex min-w-0 flex-col gap-4">
            <dl className="border-ink border-t">
              {[
                [
                  "File",
                  <span key="f" className="type-data break-all">
                    {file.name}
                  </span>,
                ],
                ["Size", formatBytes(file.size)],
                ["Type", extensionOf(file.name).toUpperCase()],
              ].map(([term, value]) => (
                <div
                  key={String(term)}
                  className="border-rule grid grid-cols-[5rem_1fr] gap-3 border-b py-2"
                >
                  <dt className="type-small text-muted">{term}</dt>
                  <dd className="type-small min-w-0">{value}</dd>
                </div>
              ))}
            </dl>

            {phase.kind === "uploading" ? (
              <div className="flex flex-col gap-2">
                <div
                  role="progressbar"
                  aria-label="Upload progress"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={percent}
                  aria-valuetext={`${formatBytes(phase.sent)} of ${formatBytes(phase.total)} sent`}
                  className="bg-sunken h-1.5 w-full"
                >
                  <div className="bg-ink h-full" style={{ width: `${percent}%` }} />
                </div>
                <p className="type-data text-ink-2">
                  {percent}% · {formatBytes(phase.sent)} of {formatBytes(phase.total)} sent
                </p>
              </div>
            ) : null}
            <p role="status" className="type-small text-ink-2 min-h-5">
              {phase.kind === "uploading"
                ? "Uploading to storage. Leaving this page cancels the upload."
                : phase.kind === "finalizing"
                  ? "Checking the stored file…"
                  : ""}
            </p>
            {phase.kind === "failed" ? (
              <ErrorState title="The upload did not finish" description={phase.message} />
            ) : null}

            <div className="flex flex-wrap gap-3">
              {phase.kind === "uploading" ? (
                <Button variant="secondary" onClick={() => controller.current?.abort()}>
                  Cancel upload
                </Button>
              ) : (
                <>
                  <Button
                    onClick={() => void send(true)}
                    loading={phase.kind === "finalizing"}
                    disabled={!uploadOrigin || busy}
                  >
                    <FileVideo aria-hidden="true" className="size-4" strokeWidth={1.5} />
                    {phase.kind === "failed" ? "Start again and analyze" : "Upload and analyze"}
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => void send(false)}
                    disabled={!uploadOrigin || busy}
                  >
                    Upload only
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={busy}
                    onClick={() => {
                      setPhase({ kind: "idle" });
                      setProblem(null);
                    }}
                  >
                    Choose another file
                  </Button>
                </>
              )}
            </div>
            <p className="type-small text-muted">
              “Upload and analyze” starts the analysis as soon as the file is accepted. Analysis
              samples one frame per second; a problem visible for less than a second can be missed.
            </p>
          </div>
        </div>
      ) : null}
    </section>
  );
}

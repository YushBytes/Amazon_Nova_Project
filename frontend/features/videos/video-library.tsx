"use client";

import { useState } from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Badge } from "@/components/ui/badge";
import { describeError } from "@/lib/api/client";
import type { Project } from "@/lib/api/projects";
import type { Video } from "@/lib/api/videos";
import { formatRelative, formatDateTime } from "@/features/projects/format";
import { formatBytes, formatTimecode, videoStatus } from "./format";
import { useProjectVideos } from "./queries";
import { UploadPanel } from "./upload-panel";

function Thumbnail({ video }: { video: Video }) {
  return (
    <div className="bg-viewer relative aspect-video w-28 shrink-0 md:w-36">
      {video.thumbnail_url ? (
        // The first analysed frame, served through the API with a media token.
        // eslint-disable-next-line @next/next/no-img-element -- token-scoped, uncacheable API image
        <img src={video.thumbnail_url} alt="" className="size-full object-contain" />
      ) : (
        <span className="type-caption text-viewer-muted absolute inset-0 flex items-center justify-center p-2 text-center">
          No preview yet
        </span>
      )}
    </div>
  );
}

function VideoRow({ video, projectId }: { video: Video; projectId: string }) {
  const status = videoStatus(video);
  const name = video.original_filename || video.video_id;
  return (
    <li className="border-rule flex gap-4 border-b py-4">
      <Thumbnail video={video} />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <Link
          href={`/projects/${projectId}/videos/${video.video_id}`}
          className="type-h4 hover:text-accent min-w-0 truncate underline-offset-4 hover:underline"
          title={name}
        >
          {name}
        </Link>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <StatusIndicator tone={status.tone} label={status.label} />
          {video.result?.is_test_provider ? <Badge tone="warning">Test provider</Badge> : null}
          <span className="type-data text-ink-2">
            {video.media ? formatTimecode(video.media.duration_seconds) : "Duration not known yet"}
          </span>
          <span className="type-data text-ink-2">{formatBytes(video.size_bytes)}</span>
          <time
            dateTime={video.updated_at}
            title={formatDateTime(video.updated_at)}
            className="type-small text-muted"
          >
            Updated {formatRelative(video.updated_at)}
          </time>
        </div>
      </div>
    </li>
  );
}

export function VideoLibrary({ project }: { project: Project }) {
  const videos = useProjectVideos(project.project_id);
  const [uploading, setUploading] = useState(false);
  const canUpload = project.access === "owner" && project.lifecycle === "active";
  const items = videos.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <section aria-labelledby="videos-heading" className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 id="videos-heading" className="type-h3">
            Videos
          </h2>
          <p className="type-small text-ink-2">
            Your uploads in this project, newest first. Only you can see them.
          </p>
        </div>
        {canUpload && !uploading ? (
          <Button onClick={() => setUploading(true)}>
            <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
            Upload video
          </Button>
        ) : null}
      </div>

      {project.lifecycle === "archived" && project.access === "owner" ? (
        <p className="type-small border-warning text-ink-2 border-l-2 pl-3">
          This project is archived: its videos stay readable, but nothing can be uploaded or
          analysed until you restore it. Analyses that were running stop at their next frame.
        </p>
      ) : null}
      {project.access === "assigned" ? (
        <p className="type-small border-info text-ink-2 border-l-2 pl-3">
          Videos are private to the account that uploaded them; this shared project shows none of
          the owner’s, and you cannot upload here.
        </p>
      ) : null}

      {uploading && canUpload ? (
        <UploadPanel projectId={project.project_id} onClose={() => setUploading(false)} />
      ) : null}

      {videos.isPending ? (
        <LoadingRegion label="Loading videos">
          <div className="flex flex-col gap-3">
            {[0, 1, 2].map((row) => (
              <Skeleton key={row} className="h-20 w-full" />
            ))}
          </div>
        </LoadingRegion>
      ) : videos.isError ? (
        <ErrorState
          title="The videos could not be loaded"
          description={describeError(videos.error)}
          onRetry={() => void videos.refetch()}
          retrying={videos.isFetching}
        />
      ) : items.length === 0 && uploading ? null : items.length === 0 ? (
        <EmptyState
          title="No videos yet"
          description={
            canUpload
              ? "Upload a short video and NovaFlow will sample it frame by frame for brand-safety concerns."
              : "Nothing has been uploaded to this project."
          }
          action={
            canUpload && !uploading ? (
              <Button variant="secondary" onClick={() => setUploading(true)}>
                Upload your first video
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <ul className="border-ink border-t" aria-label="Videos in this project">
            {items.map((video) => (
              <VideoRow key={video.video_id} video={video} projectId={project.project_id} />
            ))}
          </ul>
          {videos.hasNextPage ? (
            <Button
              variant="secondary"
              className="self-start"
              loading={videos.isFetchingNextPage}
              onClick={() => void videos.fetchNextPage()}
            >
              Show more videos
            </Button>
          ) : null}
        </>
      )}
    </section>
  );
}

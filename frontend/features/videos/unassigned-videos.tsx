"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { describeError } from "@/lib/api/client";
import type { Video } from "@/lib/api/videos";
import { useProjectList } from "@/features/projects/queries";
import { formatBytes, videoStatus } from "./format";
import { useAssignToProject, useUnassignedVideos } from "./queries";

const ACTIVE_OWNED = {
  scope: "owned",
  lifecycle: "active",
  sort: "name",
  q: "",
  limit: 50,
} as const;

function MoveRow({ video }: { video: Video }) {
  const projects = useProjectList(ACTIVE_OWNED);
  const assign = useAssignToProject();
  const [target, setTarget] = useState("");
  const options = projects.data?.pages.flatMap((p) => p.items) ?? [];
  const status = videoStatus(video);
  const selectId = `move-${video.video_id}`;
  return (
    <li className="border-rule flex flex-col gap-3 border-b py-4 md:flex-row md:items-center md:justify-between">
      <div className="flex min-w-0 flex-col gap-1">
        <span className="type-h4 truncate">{video.original_filename || video.video_id}</span>
        <span className="flex flex-wrap items-center gap-x-4">
          <StatusIndicator tone={status.tone} label={status.label} />
          <span className="type-data text-ink-2">{formatBytes(video.size_bytes)}</span>
        </span>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <label htmlFor={selectId} className="type-small text-ink-2 sr-only">
          Project for {video.original_filename || video.video_id}
        </label>
        <select
          id={selectId}
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          className="bg-raised border-control type-small h-10 rounded-sm border px-2"
        >
          <option value="">Choose a project…</option>
          {options.map((project) => (
            <option key={project.project_id} value={project.project_id}>
              {project.name}
            </option>
          ))}
        </select>
        <Button
          variant="secondary"
          disabled={!target}
          loading={assign.isPending}
          onClick={() => assign.mutate({ videoId: video.video_id, projectId: target })}
        >
          Move to project
        </Button>
      </div>
      {assign.isError ? (
        <p role="alert" className="type-small text-danger">
          {describeError(assign.error)}
        </p>
      ) : null}
    </li>
  );
}

/**
 * Videos uploaded before projects held videos (pre-Phase-3). They stay the
 * owner's, are never deleted, and can each be moved into a project once.
 * Rendered only when there are some.
 */
export function UnassignedVideos() {
  const query = useUnassignedVideos();
  if (query.isError) {
    return (
      <ErrorState
        title="Earlier uploads could not be loaded"
        description={describeError(query.error)}
        onRetry={() => void query.refetch()}
        retrying={query.isFetching}
      />
    );
  }
  const items = query.data?.items ?? [];
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="unassigned-heading" className="flex flex-col gap-3">
      <h2 id="unassigned-heading" className="type-h3">
        Earlier uploads
      </h2>
      <p className="type-body text-ink-2 max-w-prose">
        These videos were uploaded before videos belonged to projects. Move each into one of your
        projects to analyse it there; this can be done once per video.
      </p>
      <ul className="border-ink border-t">
        {items.map((video) => (
          <MoveRow key={video.video_id} video={video} />
        ))}
      </ul>
    </section>
  );
}

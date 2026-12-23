"use client";

import { useEffect, useRef } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type Query,
} from "@tanstack/react-query";
import {
  analysisAction,
  assignToProject,
  getVideo,
  listFindings,
  listIssues,
  listProjectVideos,
  listUnassignedVideos,
  type AnalysisAction,
  type FindingFilters,
  type Video,
  type VideoPage,
} from "@/lib/api/videos";
import { useAccount, userKey } from "@/features/session/session";

// Every key starts ["user", <account id>, "videos", ...] (session.tsx): a
// different account never reads this account's cached videos, and signing
// out drops them all.
function useKeys() {
  const { id } = useAccount();
  return {
    all: userKey(id, "videos"),
    project: (projectId: string) => userKey(id, "videos", "project", projectId),
    unassigned: userKey(id, "videos", "unassigned"),
    detail: (videoId: string) => userKey(id, "videos", "detail", videoId),
    issues: (videoId: string) => userKey(id, "videos", "issues", videoId),
    findings: (videoId: string, filters?: FindingFilters) =>
      filters
        ? userKey(id, "videos", "findings", videoId, filters)
        : userKey(id, "videos", "findings", videoId),
  };
}

/** True while the backend is still working on this video. */
export function isWorking(video: Video): boolean {
  return video.job.is_active || video.upload.state === "finalizing";
}

/**
 * Poll while work is in progress - 2s for the first minute, then 5s - and
 * stop as soon as the job is terminal. TanStack pauses intervals while the tab
 * is hidden and never overlaps requests for one key, so a background tab costs
 * nothing and polls cannot pile up.
 */
export function pollInterval(video: Video | undefined, now = Date.now()): number | false {
  if (!video || !isWorking(video)) return false;
  const since = Date.parse(video.job.started_at ?? video.updated_at);
  return Number.isFinite(since) && now - since > 60_000 ? 5000 : 2000;
}

export function useProjectVideos(projectId: string) {
  const keys = useKeys();
  return useInfiniteQuery({
    queryKey: keys.project(projectId),
    queryFn: ({ pageParam, signal }) => listProjectVideos(projectId, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last: VideoPage) => last.next_cursor ?? null,
    // Keep a library with work in progress fresh, on the same terms.
    refetchInterval: (query) =>
      query.state.data?.pages.some((p) => p.items.some(isWorking)) ? 5000 : false,
  });
}

export function useUnassignedVideos() {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.unassigned,
    queryFn: ({ signal }) => listUnassignedVideos(signal),
  });
}

export function useVideo(videoId: string) {
  const keys = useKeys();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: keys.detail(videoId),
    queryFn: ({ signal }) => getVideo(videoId, signal),
    refetchInterval: (q: Query<Video>) => pollInterval(q.state.data),
  });
  // When work finishes, the findings and the library are stale: refetch them.
  const wasWorking = useRef<boolean | null>(null);
  const working = query.data ? isWorking(query.data) : null;
  useEffect(() => {
    if (wasWorking.current === true && working === false) {
      void client.invalidateQueries({ queryKey: keys.findings(videoId) });
      void client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
    }
    wasWorking.current = working;
  }, [working, client, keys, videoId]);
  return query;
}

export function useFindings(videoId: string, filters: FindingFilters, enabled: boolean) {
  const keys = useKeys();
  return useInfiniteQuery({
    queryKey: keys.findings(videoId, filters),
    queryFn: ({ pageParam, signal }) => listFindings(videoId, filters, pageParam, signal),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_cursor ?? null,
    enabled,
  });
}

/** The published result as reviewable issues (ADR 0030). Polls only while a
 * correction is moving, so its status on the issue stays current. */
export function useIssues(videoId: string, enabled: boolean) {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.issues(videoId),
    queryFn: ({ signal }) => listIssues(videoId, signal),
    enabled,
    refetchInterval: (q) =>
      q.state.data?.issues?.some((i) => i.correction && MOVING.has(i.correction.state))
        ? 4000
        : false,
  });
}

// States a correction leaves on its own (building, checking); others wait for a person.
const MOVING = new Set(["processing", "reconstructing", "applied", "verifying"]);

/** Store the server's copy of a video and refresh the lists it appears in. */
export function useApplyVideo() {
  const client = useQueryClient();
  const keys = useKeys();
  return (video: Video) => {
    client.setQueryData(keys.detail(video.video_id), video);
    void client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
  };
}

/** Start, retry or cancel. Never retried automatically: each one is billable
 * or state-changing, so only an explicit click repeats it. */
export function useAnalysisAction(videoId: string) {
  const apply = useApplyVideo();
  return useMutation({
    mutationFn: (action: AnalysisAction) => analysisAction(videoId, action),
    onSuccess: apply,
  });
}

export function useAssignToProject() {
  const apply = useApplyVideo();
  return useMutation({
    mutationFn: ({ videoId, projectId }: { videoId: string; projectId: string }) =>
      assignToProject(videoId, projectId),
    onSuccess: apply,
  });
}

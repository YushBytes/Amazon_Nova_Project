import type { Metadata } from "next";
import { VideoWorkspace } from "@/features/videos/video-workspace";

// Static on purpose, like the project page: nothing about a video is rendered
// on the server, so nothing reaches anyone the API has not authorized.
export const metadata: Metadata = { title: "Video" };

export default async function VideoPage({
  params,
}: {
  params: Promise<{ projectId: string; videoId: string }>;
}) {
  const { projectId, videoId } = await params;
  return <VideoWorkspace projectId={projectId} videoId={videoId} />;
}

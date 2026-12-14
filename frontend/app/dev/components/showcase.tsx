"use client";

import { Info, Settings } from "lucide-react";
import { ViewerIllustration } from "@/components/marketing/viewer-illustration";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog, DialogClose, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/ui/icon-button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { EmptyState, ErrorState, UnavailableState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Tabs, TabsContent, TabsList } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { ToastProvider, useToast } from "@/components/ui/toast";
import { Tooltip, TooltipProvider } from "@/components/ui/tooltip";

const PAPER = [
  "canvas",
  "sunken",
  "raised",
  "ink",
  "ink-2",
  "muted",
  "rule",
  "control",
  "accent",
  "success",
  "warning",
  "info",
];
const VIEWER = [
  "viewer",
  "viewer-raised",
  "viewer-text",
  "viewer-muted",
  "viewer-dim",
  "viewer-rule",
  "viewer-finding",
];
// Literal class names so Tailwind can see them.
const TYPE = [
  ["display", "type-display"],
  ["h1", "type-h1"],
  ["h2", "type-h2"],
  ["h3", "type-h3"],
  ["h4", "type-h4"],
  ["lede", "type-lede"],
  ["body", "type-body"],
  ["small", "type-small"],
  ["label", "type-label"],
  ["caption", "type-caption"],
  ["data", "type-data"],
] as const;

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-ink flex flex-col gap-4 border-t py-8">
      <h2 className="type-caption text-muted">{title}</h2>
      {children}
    </section>
  );
}

function Swatches({ names }: { names: string[] }) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
      {names.map((name) => (
        <li key={name} className="flex flex-col gap-1.5">
          <span
            className="border-rule h-12 border"
            style={{ background: `var(--color-${name})` }}
          />
          <span className="type-data">{name}</span>
        </li>
      ))}
    </ul>
  );
}

function ToastDemo() {
  const toast = useToast();
  return (
    <>
      <Button
        variant="secondary"
        onClick={() =>
          toast({ tone: "success", title: "Saved", description: "Dismisses after 5 seconds." })
        }
      >
        Success toast
      </Button>
      <Button
        variant="secondary"
        onClick={() =>
          toast({
            tone: "danger",
            title: "Could not save",
            description: "Errors stay until dismissed.",
          })
        }
      >
        Error toast
      </Button>
    </>
  );
}

export function Showcase() {
  return (
    <TooltipProvider>
      <ToastProvider>
        <main
          id="main"
          tabIndex={-1}
          className="mx-auto max-w-(--container-app) px-5 py-12 outline-none lg:px-10"
        >
          <Badge tone="warning">Development only — not served in production</Badge>
          <h1 className="type-h1 mt-4 mb-2">Design system</h1>
          <p className="type-body text-ink-2 mb-6">
            Every token and component from DESIGN.md, for review.
          </p>

          <Block title="Colour — paper">
            <Swatches names={PAPER} />
          </Block>
          <Block title="Colour — viewer">
            <Swatches names={VIEWER} />
          </Block>

          <Block title="Typography">
            <div className="flex flex-col gap-3">
              {TYPE.map(([role, className]) => (
                <div key={role} className="grid gap-2 sm:grid-cols-[6rem_1fr] sm:items-baseline">
                  <span className="type-data text-muted">{role}</span>
                  <span className={className}>Every frame, marked up</span>
                </div>
              ))}
            </div>
          </Block>

          <Block title="Buttons">
            <div className="flex flex-wrap items-center gap-3">
              <Button>Primary</Button>
              <Button variant="secondary">Secondary</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="danger">Danger</Button>
              <Button loading>Saving</Button>
              <Button disabled>Disabled</Button>
              <Button size="sm">Small</Button>
              <Button size="lg">Large</Button>
              <IconButton
                label="Settings"
                icon={<Settings className="size-5" strokeWidth={1.5} />}
              />
            </div>
          </Block>

          <Block title="Form controls">
            <div className="grid max-w-xl gap-5">
              <Input
                label="Project name"
                placeholder="Spring campaign"
                help="Shown to everyone on the project."
              />
              <Input
                label="Owner email"
                defaultValue="not-an-email"
                error="Enter an email address, like name@example.com."
              />
              <Textarea label="Notes" help="Optional." />
              <Select
                label="Review state"
                options={[
                  { value: "proposed", label: "Proposed" },
                  { value: "approved", label: "Approved" },
                ]}
              />
              <Input label="Disabled" disabled defaultValue="Read only" />
            </div>
          </Block>

          <Block title="Status">
            <div className="flex flex-wrap gap-3">
              <Badge>Neutral</Badge>
              <Badge tone="accent">Finding</Badge>
              <Badge tone="success">Verified</Badge>
              <Badge tone="warning">Degraded</Badge>
              <Badge tone="info">Info</Badge>
            </div>
            <div className="flex flex-wrap gap-6">
              <StatusIndicator tone="success" label="Ready" />
              <StatusIndicator tone="warning" label="Degraded" />
              <StatusIndicator tone="danger" label="Unreachable" />
              <StatusIndicator tone="neutral" label="Not checked" />
            </div>
            <Spinner label="Checking…" />
          </Block>

          <Block title="Overlays and navigation">
            <div className="flex flex-wrap items-center gap-3">
              <Dialog>
                <DialogTrigger asChild>
                  <Button variant="secondary">Open dialog</Button>
                </DialogTrigger>
                <DialogContent
                  title="Approve this correction?"
                  description="A new video will be rendered. The original is never modified."
                >
                  <div className="flex justify-end gap-3">
                    <DialogClose asChild>
                      <Button variant="secondary">Cancel</Button>
                    </DialogClose>
                    <DialogClose asChild>
                      <Button>Approve</Button>
                    </DialogClose>
                  </div>
                </DialogContent>
              </Dialog>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="secondary">Open menu</Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  <DropdownMenuItem>Rename</DropdownMenuItem>
                  <DropdownMenuItem disabled>Duplicate</DropdownMenuItem>
                  <DropdownMenuItem destructive>Delete</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
              <Tooltip content="Tooltips repeat information; they never hold it alone.">
                <Button variant="ghost">
                  <Info aria-hidden="true" className="size-4" strokeWidth={1.5} />
                  Hover or focus me
                </Button>
              </Tooltip>
              <ToastDemo />
            </div>
            <Tabs defaultValue="findings" className="max-w-xl">
              <TabsList
                label="Example tabs"
                tabs={[
                  { value: "findings", label: "Findings" },
                  { value: "history", label: "History" },
                ]}
              />
              <TabsContent value="findings" className="type-body py-4">
                Findings content.
              </TabsContent>
              <TabsContent value="history" className="type-body py-4">
                History content.
              </TabsContent>
            </Tabs>
          </Block>

          <Block title="Surfaces and states">
            <Card className="max-w-xl">
              <CardHeader
                title="Card"
                description="Raised paper, a hairline border, no radius, no shadow."
              />
              <CardBody>
                <p className="type-body">Prefer rules before reaching for a card.</p>
              </CardBody>
            </Card>
            <Separator />
            <div className="grid gap-6 lg:grid-cols-3">
              <EmptyState
                title="No videos yet"
                description="Upload a video to start an analysis."
              />
              <ErrorState
                title="Could not load findings"
                description="The backend could not be reached."
                onRetry={() => undefined}
              />
              <UnavailableState
                title="Brand policies"
                phase="Phase 4"
                description="Per-project rules arrive in Phase 4."
              />
            </div>
            <LoadingRegion label="Loading example">
              <div className="flex max-w-xl flex-col gap-2">
                <Skeleton className="h-6 w-48" />
                <Skeleton className="h-12" />
              </div>
            </LoadingRegion>
          </Block>

          <Block title="Viewer">
            <div className="max-w-2xl">
              <ViewerIllustration />
            </div>
          </Block>
        </main>
      </ToastProvider>
    </TooltipProvider>
  );
}

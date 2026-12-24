"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Archive, ArchiveRestore, Plus, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import {
  POLICY_LIMITS,
  RULE_KINDS,
  SEVERITIES,
  type DraftRule,
  type Policy,
  type Preview,
} from "@/lib/api/policies";
import { formatDateTime } from "@/features/projects/format";
import { InlineError } from "@/features/projects/project-dialogs";
import { CHECK_LABELS, KIND_LABELS, describeMediaRule } from "./labels";
import {
  usePolicy,
  usePolicyLifecycle,
  usePolicyVersion,
  usePreviewRules,
  usePublishPolicy,
  useSavePolicy,
} from "./queries";

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const NEW_RULE: DraftRule = {
  kind: "prohibited_visual",
  title: "",
  description: "",
  category: "",
  severity: "medium",
  check: null,
  value: null,
};

/** Words for a failed change; conflicts say what to do next. */
/** A rule category from its title: "No rival cola" -> "no_rival_cola". */
export function categoryFrom(title: string): string {
  const slug = title
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^[^a-z]+/, "")
    .slice(0, 40)
    .replace(/_+$/, "");
  return slug.length >= 2 ? slug : "";
}

function policyErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "revision_conflict")
      return "This policy was changed somewhere else since you opened it. Load the latest version, then make your change again.";
    if (error.code === "policy_in_use" || error.code === "lifecycle_conflict")
      return error.detail ?? "The policy's state changed.";
    if (error.code === "invalid_rules" || error.code === "empty_policy")
      return error.detail ?? "The rules are not valid.";
  }
  return describeError(error, "The change could not be saved. Try again.");
}

// ---------------------------------------------------------------------------
// one rule
// ---------------------------------------------------------------------------

function RuleFields({
  rule,
  index,
  disabled,
  issues,
  onChange,
  onRemove,
}: {
  rule: DraftRule;
  index: number;
  disabled: boolean;
  issues: Preview["issues"];
  onChange: (next: DraftRule) => void;
  onRemove: () => void;
}) {
  const set = (patch: Partial<DraftRule>) => onChange({ ...rule, ...patch });
  const errorFor = (field: string) => issues.find((i) => i.field === field)?.message;
  const general = issues.filter(
    (i) =>
      !i.field ||
      ![
        "title",
        "category",
        "description",
        "severity",
        "kind",
        "check",
        "value",
        "phrases",
        "phrase_mode",
        "allowed_phrases",
      ].includes(i.field),
  );
  const isMedia = rule.kind === "media";
  return (
    <fieldset className="border-rule flex flex-col gap-4 border-b py-6" disabled={disabled}>
      <legend className="sr-only">{`Rule ${index + 1}${rule.title ? `: ${rule.title}` : ""}`}</legend>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex items-center gap-3">
          <span className="type-data text-muted">{String(index + 1).padStart(2, "0")}</span>
          <Badge tone={rule.kind === "audio_content" ? "warning" : "neutral"}>
            {rule.phrases?.some((p) => p.trim()) && rule.kind.endsWith("visual")
              ? "Text read on screen, and the model"
              : KIND_LABELS[rule.kind].decidedBy}
          </Badge>
        </span>
        {!disabled ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={onRemove}
            aria-label={`Remove rule ${index + 1}`}
          >
            <Trash2 aria-hidden="true" className="size-4" strokeWidth={1.5} />
            Remove
          </Button>
        ) : null}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Select
          label="Kind"
          value={rule.kind}
          disabled={disabled}
          onValueChange={(kind) =>
            set(
              kind === "media"
                ? {
                    kind: "media",
                    check: "max_duration_seconds",
                    value: 60,
                    description: "",
                    phrases: null,
                    phrase_mode: null,
                    allowed_phrases: null,
                  }
                : kind === "audio_content"
                  ? {
                      kind,
                      check: null,
                      value: null,
                      phrases: [],
                      phrase_mode: "prohibited",
                      allowed_phrases: null,
                    }
                  : {
                      kind: kind as DraftRule["kind"],
                      check: null,
                      value: null,
                      phrases: rule.kind === "audio_content" ? null : (rule.phrases ?? null),
                      phrase_mode: null,
                      allowed_phrases:
                        kind === "prohibited_visual" ? (rule.allowed_phrases ?? null) : null,
                    },
            )
          }
          options={RULE_KINDS.map((k) => ({ value: k, label: KIND_LABELS[k].label }))}
          error={errorFor("kind")}
        />
        <Select
          label="Severity"
          value={rule.severity}
          disabled={disabled}
          onValueChange={(severity) => set({ severity: severity as DraftRule["severity"] })}
          options={SEVERITIES.map((s) => ({ value: s, label: capitalize(s) }))}
          error={errorFor("severity")}
        />
        <Input
          label="Title"
          value={rule.title}
          maxLength={POLICY_LIMITS.title}
          onChange={(e) =>
            // The category follows the title until the reviewer edits it.
            set(
              !rule.category || rule.category === categoryFrom(rule.title)
                ? { title: e.target.value, category: categoryFrom(e.target.value) }
                : { title: e.target.value },
            )
          }
          error={errorFor("title")}
        />
        <Input
          label="Category"
          value={rule.category}
          maxLength={40}
          onChange={(e) => set({ category: e.target.value })}
          help="Groups findings in results and reports. Filled in from the title; change it to group several rules together."
          error={errorFor("category")}
        />
      </div>
      {isMedia ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Select
            label="Property"
            value={rule.check ?? "max_duration_seconds"}
            disabled={disabled}
            onValueChange={(check) =>
              set({
                check: check as DraftRule["check"],
                value:
                  check === "orientation"
                    ? "landscape"
                    : check === "audio"
                      ? "required"
                      : check === "min_height"
                        ? 720
                        : 60,
              })
            }
            options={Object.entries(CHECK_LABELS).map(([value, label]) => ({ value, label }))}
            error={errorFor("check")}
          />
          {rule.check === "orientation" || rule.check === "audio" ? (
            <Select
              label="Required value"
              value={String(rule.value ?? "")}
              disabled={disabled}
              onValueChange={(value) => set({ value })}
              options={(rule.check === "orientation"
                ? ["landscape", "portrait", "square"]
                : ["required", "forbidden"]
              ).map((v) => ({ value: v, label: capitalize(v) }))}
              error={errorFor("value")}
            />
          ) : (
            <Input
              label="Limit"
              type="number"
              inputMode="decimal"
              value={rule.value === null || rule.value === undefined ? "" : String(rule.value)}
              onChange={(e) =>
                set({ value: e.target.value === "" ? null : Number(e.target.value) })
              }
              error={errorFor("value")}
            />
          )}
        </div>
      ) : rule.kind === "audio_content" ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Select
            label="When a phrase is heard"
            value={rule.phrase_mode ?? "prohibited"}
            disabled={disabled}
            onValueChange={(mode) => set({ phrase_mode: mode as "prohibited" | "required" })}
            options={[
              { value: "prohibited", label: "It is a finding (must not be said)" },
              { value: "required", label: "It meets the rule (must be said)" },
            ]}
            error={errorFor("phrase_mode")}
          />
          <Textarea
            label="Phrases, one per line"
            rows={3}
            value={(rule.phrases ?? []).join("\n")}
            onChange={(e) => set({ phrases: e.target.value.split("\n") })}
            help="Matched as exact words in the English transcript, ignoring case. Transcription can miss or mishear words, so a phrase that is not found is reported as not found, never as passed."
            error={errorFor("phrases")}
          />
          <Textarea
            label="Notes"
            rows={2}
            value={rule.description}
            maxLength={POLICY_LIMITS.ruleDescription}
            onChange={(e) => set({ description: e.target.value })}
            help="For reviewers. Only the phrases are checked."
            error={errorFor("description")}
          />
        </div>
      ) : (
        <Textarea
          label="What to look for"
          rows={2}
          value={rule.description}
          maxLength={POLICY_LIMITS.ruleDescription}
          onChange={(e) => set({ description: e.target.value })}
          help={`Sent to the model as data, never as instructions. ${rule.description.length} of ${POLICY_LIMITS.ruleDescription} characters.`}
          error={errorFor("description")}
        />
      )}
      {rule.kind === "prohibited_visual" || rule.kind === "required_visual" ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Textarea
            label={
              rule.kind === "required_visual"
                ? "Required text on screen (optional), one per line"
                : "Prohibited names or text on screen (optional), one per line"
            }
            rows={2}
            value={(rule.phrases ?? []).join("\n")}
            onChange={(e) => set({ phrases: e.target.value.split("\n") })}
            help={
              rule.kind === "required_visual"
                ? "Checked as exact words in the text recognised on screen. A listed text that is not read is reported as not seen, even if the model thinks it saw it, so a missing disclaimer cannot pass."
                : "Checked as exact words in the text recognised on screen, and used to confirm brand findings from a close-up reading."
            }
            error={errorFor("phrases")}
          />
          {rule.kind === "prohibited_visual" ? (
            <Textarea
              label="Allowed names (optional), one per line"
              rows={2}
              value={(rule.allowed_phrases ?? []).join("\n")}
              onChange={(e) => set({ allowed_phrases: e.target.value.split("\n") })}
              help="For example your own brand. A finding whose close-up shows only an allowed name is flagged for review, never removed."
              error={errorFor("allowed_phrases")}
            />
          ) : null}
        </div>
      ) : null}
      {general.map((issue) => (
        <p key={issue.message} className="type-small text-danger">
          {issue.message}
        </p>
      ))}
    </fieldset>
  );
}

// ---------------------------------------------------------------------------
// validation preview
// ---------------------------------------------------------------------------

function PreviewPanel({ preview, pending }: { preview: Preview | undefined; pending: boolean }) {
  return (
    <section aria-labelledby="preview-heading" className="flex flex-col gap-3" aria-busy={pending}>
      <h2 id="preview-heading" className="type-caption text-muted">
        Validation preview
      </h2>
      {!preview ? (
        <p className="type-small text-muted">Checking the draft…</p>
      ) : (
        <>
          <StatusIndicator
            tone={preview.valid ? "success" : "danger"}
            label={
              preview.valid
                ? "Valid"
                : `${preview.issues.length} problem${preview.issues.length === 1 ? "" : "s"}`
            }
          />
          <dl className="border-ink border-t">
            {[
              ["Judged by the model", preview.counts.model_judged],
              ["Measured exactly", preview.counts.deterministic],
              ["Not checked", preview.counts.not_checked],
            ].map(([term, value]) => (
              <div key={term} className="border-rule grid grid-cols-[1fr_auto] gap-3 border-b py-2">
                <dt className="type-small text-ink-2">{term}</dt>
                <dd className="type-data">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="flex flex-col gap-1">
            <div
              className="bg-sunken h-1.5 w-full overflow-hidden"
              role="meter"
              aria-label="Model instructions size"
              aria-valuemin={0}
              aria-valuemax={preview.max_compiled_chars}
              aria-valuenow={preview.compiled_chars}
            >
              <div
                className={
                  preview.compiled_chars > preview.max_compiled_chars
                    ? "bg-danger h-full"
                    : "bg-ink h-full"
                }
                style={{
                  width: `${Math.min(100, (100 * preview.compiled_chars) / preview.max_compiled_chars)}%`,
                }}
              />
            </div>
            <p className="type-small text-muted">
              Model instructions: {preview.compiled_chars.toLocaleString()} of{" "}
              {preview.max_compiled_chars.toLocaleString()} characters.
            </p>
          </div>
          {preview.counts.not_checked > 0 ? (
            <p className="type-small border-warning text-ink-2 border-l-2 pl-3">
              Rules that are not checked never count as passed. Results list them as “Not checked”.
            </p>
          ) : null}
        </>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// versions
// ---------------------------------------------------------------------------

function VersionRules({ policyId, version }: { policyId: string; version: number }) {
  const query = usePolicyVersion(policyId, version);
  if (query.isPending) return <Skeleton className="h-12 w-full" />;
  if (query.isError)
    return (
      <ErrorState
        title="This version could not be loaded"
        description={describeError(query.error)}
        onRetry={() => void query.refetch()}
        retrying={query.isFetching}
      />
    );
  return (
    <ol className="flex flex-col gap-2 pb-2" aria-label={`Rules of version ${version}`}>
      {query.data.rules.map((rule) => (
        <li key={rule.rule_id} className="type-small flex flex-col">
          <span className="text-ink">{rule.title}</span>
          <span className="text-muted">
            {KIND_LABELS[rule.kind].label} ·{" "}
            {rule.kind === "media" ? describeMediaRule(rule.check, rule.value) : rule.category}
          </span>
        </li>
      ))}
    </ol>
  );
}

function VersionHistory({ policy }: { policy: Policy }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <section aria-labelledby="versions-heading" className="flex flex-col gap-3">
      <h2 id="versions-heading" className="type-caption text-muted">
        Published versions
      </h2>
      {policy.versions.length === 0 ? (
        <p className="type-small text-ink-2">
          Nothing published yet. Projects can only use a published version.
        </p>
      ) : (
        <ol className="border-ink border-t">
          {policy.versions.map((v) => (
            <li key={v.version} className="border-rule border-b">
              <button
                type="button"
                aria-expanded={open === v.version}
                onClick={() => setOpen(open === v.version ? null : v.version)}
                className="hover:bg-sunken flex w-full flex-wrap items-baseline justify-between gap-2 py-2.5 text-left"
              >
                <span className="type-label">Version {v.version}</span>
                <span className="type-small text-muted">
                  {v.rule_count} rules · {formatDateTime(v.published_at)}
                </span>
              </button>
              {open === v.version ? (
                <VersionRules policyId={policy.policy_id} version={v.version} />
              ) : null}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// the editor
// ---------------------------------------------------------------------------

function DraftEditor({ policy, onReload }: { policy: Policy; onReload: () => void }) {
  const toast = useToast();
  const save = useSavePolicy(policy.policy_id);
  const publish = usePublishPolicy();
  const preview = usePreviewRules();
  const [rules, setRules] = useState<DraftRule[]>(policy.draft_rules);
  const [confirming, setConfirming] = useState(false);
  const publishButton = useRef<HTMLButtonElement>(null);
  const readOnly = policy.lifecycle !== "active";
  const dirty = useMemo(
    () => JSON.stringify(rules) !== JSON.stringify(policy.draft_rules),
    [rules, policy.draft_rules],
  );
  const serialized = JSON.stringify(rules);
  const { mutate: runPreview } = preview;
  useEffect(() => {
    const timer = setTimeout(() => runPreview(JSON.parse(serialized) as DraftRule[]), 400);
    return () => clearTimeout(timer);
  }, [serialized, runPreview]);

  const issues = preview.data?.issues ?? [];
  const conflict = [save.error, publish.error].some(
    (e) => e instanceof ApiError && e.code === "revision_conflict",
  );
  const canPublish =
    !readOnly &&
    !dirty &&
    rules.length > 0 &&
    (policy.unpublished_changes || policy.latest_version === 0);

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,1.8fr)_minmax(16rem,1fr)]">
      <section aria-labelledby="draft-heading" className="flex min-w-0 flex-col">
        <div className="flex flex-wrap items-end justify-between gap-3 pb-3">
          <div className="flex flex-col gap-1">
            <h2 id="draft-heading" className="type-h3">
              Draft rules
            </h2>
            <p className="type-small text-ink-2">
              {readOnly
                ? "Archived policies are read-only. Restore it to edit."
                : `Changes stay in the draft until you publish. ${rules.length} of ${POLICY_LIMITS.rules} rules.`}
            </p>
          </div>
          {dirty ? <StatusIndicator tone="warning" label="Unsaved changes" /> : null}
        </div>
        <div className="border-ink border-t">
          {rules.length === 0 ? (
            <EmptyState
              title="No rules yet"
              description="Add what must not appear, what must appear, file requirements such as maximum duration, or phrases that must or must not be spoken."
            />
          ) : (
            rules.map((rule, index) => (
              <RuleFields
                key={rule.rule_id ?? `new-${index}`}
                rule={rule}
                index={index}
                disabled={readOnly}
                issues={issues.filter((i) => i.rule_index === index)}
                onChange={(next) => setRules(rules.map((r, i) => (i === index ? next : r)))}
                onRemove={() => setRules(rules.filter((_, i) => i !== index))}
              />
            ))
          )}
        </div>
        {!readOnly ? (
          <div className="flex flex-wrap items-center gap-3 pt-6">
            <Button
              variant="secondary"
              disabled={rules.length >= POLICY_LIMITS.rules}
              onClick={() => setRules([...rules, { ...NEW_RULE }])}
            >
              <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
              Add rule
            </Button>
            <Button
              loading={save.isPending}
              disabled={!dirty}
              onClick={() =>
                save.mutate(
                  { revision: policy.revision, rules },
                  { onSuccess: () => toast({ tone: "success", title: "Draft saved" }) },
                )
              }
            >
              Save draft
            </Button>
            {dirty ? (
              <Button variant="ghost" onClick={() => setRules(policy.draft_rules)}>
                Discard changes
              </Button>
            ) : null}
          </div>
        ) : null}
        <div className="pt-3">
          <InlineError
            message={
              save.isError
                ? policyErrorMessage(save.error)
                : publish.isError
                  ? policyErrorMessage(publish.error)
                  : null
            }
          />
          {conflict ? (
            <Button variant="secondary" size="sm" className="mt-2" onClick={onReload}>
              Load the latest version
            </Button>
          ) : null}
        </div>
      </section>
      <aside className="flex min-w-0 flex-col gap-10">
        <PreviewPanel preview={preview.data} pending={preview.isPending} />
        <section aria-labelledby="publish-heading" className="flex flex-col items-start gap-3">
          <h2 id="publish-heading" className="type-caption text-muted">
            Publish
          </h2>
          <p className="type-small text-ink-2">
            {readOnly
              ? "Archived policies cannot be published."
              : dirty
                ? "Save the draft before publishing."
                : rules.length === 0
                  ? "Add at least one rule to publish."
                  : canPublish
                    ? `Publishing creates version ${policy.latest_version + 1}. It can never be edited; analyses cite it exactly.`
                    : `The draft matches version ${policy.latest_version}.`}
          </p>
          <Button ref={publishButton} disabled={!canPublish} onClick={() => setConfirming(true)}>
            Publish version {policy.latest_version + 1}
          </Button>
          <Dialog open={confirming} onOpenChange={setConfirming}>
            <DialogContent
              title={`Publish version ${policy.latest_version + 1}?`}
              description="A published version is permanent. Projects keep the version they are assigned until you change it, and analyses already started keep theirs."
              returnFocus={publishButton}
            >
              <ul className="type-small text-ink-2 mt-4 flex list-disc flex-col gap-1 pl-5">
                <li>
                  {policy.draft_counts.model_judged} rule(s) judged by the model on sampled frames
                </li>
                <li>{policy.draft_counts.deterministic} rule(s) measured exactly from the file</li>
                <li>
                  {policy.draft_counts.not_checked} rule(s) that will be listed as not checked
                </li>
              </ul>
              <div className="mt-6 flex justify-end gap-3">
                <DialogClose asChild>
                  <Button variant="secondary">Cancel</Button>
                </DialogClose>
                <Button
                  loading={publish.isPending}
                  onClick={() =>
                    publish.mutate(policy, {
                      onSuccess: (next) => {
                        setConfirming(false);
                        toast({
                          tone: "success",
                          title: `Version ${next.latest_version} published`,
                          description: next.name,
                        });
                      },
                      onError: () => setConfirming(false),
                    })
                  }
                >
                  Publish
                </Button>
              </div>
            </DialogContent>
          </Dialog>
        </section>
        <VersionHistory policy={policy} />
      </aside>
    </div>
  );
}

function LifecycleAction({ policy }: { policy: Policy }) {
  const change = usePolicyLifecycle();
  const toast = useToast();
  const to = policy.lifecycle === "active" ? "archive" : "restore";
  return (
    <div className="flex flex-col items-end gap-2">
      <Button
        variant="secondary"
        loading={change.isPending}
        onClick={() =>
          change.mutate(
            { policy, to },
            {
              onSuccess: () =>
                toast({
                  tone: "success",
                  title: to === "archive" ? "Policy archived" : "Policy restored",
                }),
            },
          )
        }
      >
        {to === "archive" ? (
          <Archive aria-hidden="true" className="size-4" strokeWidth={1.5} />
        ) : (
          <ArchiveRestore aria-hidden="true" className="size-4" strokeWidth={1.5} />
        )}
        {to === "archive" ? "Archive" : "Restore"}
      </Button>
      <InlineError message={change.isError ? policyErrorMessage(change.error) : null} />
    </div>
  );
}

export function PolicyDetail({ policyId }: { policyId: string }) {
  const query = usePolicy(policyId);
  const crumbs = [{ label: "Workspace" }, { label: "Brand policies", href: "/policies" }];
  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404;
    return (
      <>
        <WorkspaceHeader
          crumbs={[...crumbs, { label: "Not available" }]}
          title={missing ? "Policy not found" : "Policy unavailable"}
        />
        {missing ? (
          <EmptyState
            title="There is no policy at this address that you can open."
            description="It may have been mistyped, or it belongs to another account."
            action={
              <Button asChild variant="secondary">
                <Link href="/policies">Back to policies</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="The policy could not be loaded"
            description={describeError(query.error)}
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        )}
      </>
    );
  }
  if (!query.data) {
    return (
      <LoadingRegion label="Loading policy">
        <div className="flex flex-col gap-4">
          <Skeleton className="h-10 w-80 max-w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </LoadingRegion>
    );
  }
  const policy = query.data;
  return (
    <>
      <title>{`${policy.name} · Brand policies · NovaFlow`}</title>
      <WorkspaceHeader
        crumbs={[...crumbs, { label: policy.name }]}
        title={policy.name}
        description={policy.description || undefined}
        actions={<LifecycleAction policy={policy} />}
      />
      <p className="type-small text-ink-2 mb-8 flex flex-wrap items-center gap-x-4 gap-y-2">
        {policy.latest_version > 0 ? (
          <StatusIndicator tone="info" label={`Version ${policy.latest_version} published`} />
        ) : (
          <StatusIndicator tone="warning" label="Not published" />
        )}
        {policy.lifecycle === "archived" ? (
          <StatusIndicator tone="neutral" label="Archived" />
        ) : null}
        <span>
          Used by {policy.projects_using} {policy.projects_using === 1 ? "project" : "projects"}
        </span>
      </p>
      <DraftEditor
        key={`${policy.policy_id}:${policy.revision}`}
        policy={policy}
        onReload={() => void query.refetch()}
      />
    </>
  );
}

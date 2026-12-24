"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CircleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { ApiError, describeError } from "@/lib/api/client";
import { PROJECT_LIMITS, type Project } from "@/lib/api/projects";
import {
  useCreateProject,
  useLifecycleChange,
  useRefreshProject,
  useUpdateProject,
} from "./queries";

export function LifecycleIndicator({ lifecycle }: { lifecycle: Project["lifecycle"] }) {
  return lifecycle === "active" ? (
    <StatusIndicator tone="info" label="Active" />
  ) : (
    <StatusIndicator tone="neutral" label="Archived" />
  );
}

/** Words for a failed project change; conflicts explain what to do next. */
export function projectErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "revision_conflict")
      return "This project was changed somewhere else since you opened it. Load the latest version, then make your change again.";
    if (error.code === "lifecycle_conflict") return error.detail ?? "The project's state changed.";
    if (error.code === "project_not_found")
      return "This project no longer exists, or you no longer have access to it.";
    if (error.code === "read_only") return "This project is shared with you read-only.";
  }
  return describeError(error, "The change could not be saved. Try again.");
}

export function InlineError({ message }: { message: string | null }) {
  return (
    <div role="alert">
      {message ? (
        <p className="type-small text-danger border-danger flex items-start gap-2 border-l-2 py-1 pl-3">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" strokeWidth={1.5} />
          {message}
        </p>
      ) : null}
    </div>
  );
}

type FieldErrors = Partial<Record<"name" | "description" | "brands", string>>;

/** "NovaFlow, NOVA" -> ["NovaFlow", "NOVA"]; the server validates again. */
const parseBrands = (text: string) =>
  text
    .split(/[,\n]/)
    .map((name) => name.trim())
    .filter(Boolean);

function validate(name: string, description: string, brands: string[]): FieldErrors {
  const errors: FieldErrors = {};
  if (!name.trim()) errors.name = "Give the project a name.";
  else if (name.trim().length > PROJECT_LIMITS.name)
    errors.name = `Use ${PROJECT_LIMITS.name} characters or fewer.`;
  if (description.trim().length > PROJECT_LIMITS.description)
    errors.description = `Use ${PROJECT_LIMITS.description} characters or fewer.`;
  if (brands.length > PROJECT_LIMITS.brandNames)
    errors.brands = `List at most ${PROJECT_LIMITS.brandNames} names.`;
  else if (brands.some((b) => b.length < 2 || b.length > PROJECT_LIMITS.brandName))
    errors.brands = `Each name must be 2 to ${PROJECT_LIMITS.brandName} characters.`;
  return errors;
}

/** The three project fields, shared by the create dialog and settings page. */
export function ProjectFields({
  defaults,
  errors,
}: {
  defaults?: { name: string; description: string; brand_names?: string[] };
  errors: FieldErrors;
}) {
  const [description, setDescription] = useState(defaults?.description ?? "");
  return (
    <>
      <Input
        label="Name"
        name="name"
        defaultValue={defaults?.name}
        maxLength={PROJECT_LIMITS.name}
        autoComplete="off"
        error={errors.name}
      />
      <Input
        label="Your brand names"
        name="brands"
        defaultValue={defaults?.brand_names?.join(", ")}
        autoComplete="off"
        help="Optional, separated by commas. Include short forms and product names, so they are not flagged as another company’s branding."
        error={errors.brands}
      />
      <Textarea
        label="Description"
        name="description"
        rows={3}
        value={description}
        onChange={(event) => setDescription(event.target.value)}
        maxLength={PROJECT_LIMITS.description}
        help={`Optional. What the project is for. ${description.length} of ${PROJECT_LIMITS.description} characters.`}
        error={errors.description}
      />
    </>
  );
}

function readForm(form: HTMLFormElement) {
  const data = new FormData(form);
  return {
    name: String(data.get("name") ?? ""),
    description: String(data.get("description") ?? ""),
    brands: parseBrands(String(data.get("brands") ?? "")),
  };
}

function useFocusInvalid(errors: FieldErrors) {
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    form.current?.querySelector<HTMLElement>("[aria-invalid='true']")?.focus();
  }, [errors]);
  return form;
}

export function CreateProjectDialog({
  open,
  onOpenChange,
  returnFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  returnFocus?: React.RefObject<HTMLElement | null>;
}) {
  const router = useRouter();
  const toast = useToast();
  const create = useCreateProject();
  const [errors, setErrors] = useState<FieldErrors>({});
  const form = useFocusInvalid(errors);

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (create.isPending) return;
    const { name, description, brands } = readForm(event.currentTarget);
    const found = validate(name, description, brands);
    setErrors(found);
    if (Object.keys(found).length) return;
    create.mutate(
      { name: name.trim(), description: description.trim(), brand_names: brands },
      {
        onSuccess: (project) => {
          onOpenChange(false);
          toast({ tone: "success", title: "Project created", description: project.name });
          router.push(`/projects/${project.project_id}`);
        },
      },
    );
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          create.reset();
          setErrors({});
        }
        onOpenChange(next);
      }}
    >
      <DialogContent
        title="New project"
        description="A private workspace. Only you can see it."
        returnFocus={returnFocus}
      >
        <form ref={form} noValidate onSubmit={onSubmit} className="mt-4 flex flex-col gap-5">
          <ProjectFields errors={errors} />
          <InlineError message={create.isError ? projectErrorMessage(create.error) : null} />
          <div className="flex justify-end gap-3">
            <DialogClose asChild>
              <Button variant="secondary">Cancel</Button>
            </DialogClose>
            <Button type="submit" loading={create.isPending}>
              Create project
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Inline edit form (settings page). Saves the fields together. */
export function EditProjectForm({ project }: { project: Project }) {
  const toast = useToast();
  const update = useUpdateProject(project.project_id);
  const refresh = useRefreshProject();
  const [errors, setErrors] = useState<FieldErrors>({});
  const form = useFocusInvalid(errors);
  const conflict = update.error instanceof ApiError && update.error.code === "revision_conflict";

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (update.isPending) return;
    const { name, description, brands } = readForm(event.currentTarget);
    const found = validate(name, description, brands);
    setErrors(found);
    if (Object.keys(found).length) return;
    update.mutate(
      {
        revision: project.revision,
        name: name.trim(),
        description: description.trim(),
        brand_names: brands,
      },
      { onSuccess: () => toast({ tone: "success", title: "Changes saved" }) },
    );
  }

  return (
    // Keyed on the revision: loading a newer version resets the fields to it.
    <form
      key={project.revision}
      ref={form}
      noValidate
      onSubmit={onSubmit}
      className="flex max-w-xl flex-col gap-5"
    >
      <ProjectFields defaults={project} errors={errors} />
      <InlineError message={update.isError ? projectErrorMessage(update.error) : null} />
      <div className="flex flex-wrap gap-3">
        <Button type="submit" loading={update.isPending}>
          Save changes
        </Button>
        {conflict ? (
          <Button
            variant="secondary"
            onClick={() => {
              update.reset();
              void refresh(project.project_id);
            }}
          >
            Load the latest version
          </Button>
        ) : null}
      </div>
    </form>
  );
}

/** Archive asks first; restore does not (it is the safe direction). */
export function ArchiveDialog({
  project,
  open,
  onOpenChange,
  onArchived,
  returnFocus,
}: {
  project: Project;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onArchived?: () => void;
  returnFocus?: React.RefObject<HTMLElement | null>;
}) {
  const toast = useToast();
  const change = useLifecycleChange();
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) change.reset();
        onOpenChange(next);
      }}
    >
      <DialogContent
        title={`Archive “${project.name}”?`}
        description="It leaves your active list but nothing in it is deleted. You can restore it at any time."
        returnFocus={returnFocus}
      >
        <div className="mt-5 flex flex-col gap-4">
          <InlineError message={change.isError ? projectErrorMessage(change.error) : null} />
          <div className="flex justify-end gap-3">
            <DialogClose asChild>
              <Button variant="secondary">Cancel</Button>
            </DialogClose>
            <Button
              loading={change.isPending}
              onClick={() =>
                change.mutate(
                  { project, to: "archived" },
                  {
                    onSuccess: () => {
                      onOpenChange(false);
                      toast({
                        tone: "success",
                        title: "Project archived",
                        description: project.name,
                      });
                      onArchived?.();
                    },
                  },
                )
              }
            >
              Archive project
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function useRestore() {
  const toast = useToast();
  const change = useLifecycleChange();
  return {
    pending: change.isPending,
    error: change.isError ? projectErrorMessage(change.error) : null,
    restore: (project: Project) =>
      change.mutate(
        { project, to: "active" },
        {
          onSuccess: () =>
            toast({ tone: "success", title: "Project restored", description: project.name }),
          onError: (error) =>
            toast({
              tone: "danger",
              title: "Not restored",
              description: projectErrorMessage(error),
            }),
        },
      ),
  };
}

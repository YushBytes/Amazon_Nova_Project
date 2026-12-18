"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createPolicy,
  getPolicy,
  getPolicyVersion,
  listPolicies,
  previewRules,
  publishPolicy,
  setPolicyLifecycle,
  updatePolicy,
  type DraftRule,
  type Policy,
} from "@/lib/api/policies";
import { assignProjectPolicy, type Project } from "@/lib/api/projects";
import { useAccount, userKey } from "@/features/session/session";

// Every key starts ["user", <account id>, ...]: see session.tsx.
function useKeys() {
  const { id } = useAccount();
  return {
    all: userKey(id, "policies"),
    list: (lifecycle: string) => userKey(id, "policies", "list", lifecycle),
    detail: (policyId: string) => userKey(id, "policies", "detail", policyId),
    version: (policyId: string, version: number) =>
      userKey(id, "policies", "version", policyId, version),
    projects: userKey(id, "projects"),
    project: (projectId: string) => userKey(id, "projects", "detail", projectId),
  };
}

export function usePolicyList(lifecycle: "active" | "archived") {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.list(lifecycle),
    queryFn: ({ signal }) => listPolicies(lifecycle, signal),
  });
}

export function usePolicy(policyId: string) {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.detail(policyId),
    queryFn: ({ signal }) => getPolicy(policyId, signal),
  });
}

export function usePolicyVersion(policyId: string, version: number | null) {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.version(policyId, version ?? 0),
    queryFn: ({ signal }) => getPolicyVersion(policyId, version ?? 0, signal),
    enabled: version !== null && version > 0,
    // Published versions never change.
    staleTime: Infinity,
  });
}

/** Store the server's copy, then refresh lists. Never optimistic. */
function useApplyPolicy() {
  const client = useQueryClient();
  const keys = useKeys();
  return (policy: Policy) => {
    client.setQueryData(keys.detail(policy.policy_id), policy);
    void client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
  };
}

export function useCreatePolicy() {
  const apply = useApplyPolicy();
  return useMutation({ mutationFn: createPolicy, onSuccess: apply });
}

export function useSavePolicy(policyId: string) {
  const apply = useApplyPolicy();
  return useMutation({
    mutationFn: (body: {
      revision: number;
      name?: string;
      description?: string;
      rules?: DraftRule[];
    }) => updatePolicy(policyId, body),
    onSuccess: apply,
  });
}

export function usePublishPolicy() {
  const apply = useApplyPolicy();
  return useMutation({
    mutationFn: (policy: Policy) => publishPolicy(policy.policy_id, policy.revision),
    onSuccess: apply,
  });
}

export function usePolicyLifecycle() {
  const apply = useApplyPolicy();
  return useMutation({
    mutationFn: ({ policy, to }: { policy: Policy; to: "archive" | "restore" }) =>
      setPolicyLifecycle(policy.policy_id, policy.revision, to),
    onSuccess: apply,
  });
}

/** A one-off validation of unsaved rules; nothing is stored. */
export function usePreviewRules() {
  return useMutation({ mutationFn: (rules: DraftRule[]) => previewRules(rules) });
}

export function useAssignPolicy(project: Project) {
  const client = useQueryClient();
  const keys = useKeys();
  return useMutation({
    mutationFn: (pin: { policy_id: string; version: number } | null) =>
      assignProjectPolicy(project.project_id, {
        revision: project.revision,
        policy_id: pin?.policy_id ?? null,
        version: pin?.version ?? null,
      }),
    onSuccess: (updated) => {
      client.setQueryData(keys.project(updated.project_id), updated);
      void client.invalidateQueries({ queryKey: keys.projects, refetchType: "active" });
      // A policy's "used by N projects" count changed.
      void client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
    },
  });
}

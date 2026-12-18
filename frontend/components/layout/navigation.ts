/** Application areas in roadmap order. Only `href` items exist today. */
export interface AppNavItem {
  label: string;
  href?: string;
  /** For items that are not built: the phase that builds them. */
  phase?: string;
}

export const APP_NAV: ReadonlyArray<{ group: string; items: ReadonlyArray<AppNavItem> }> = [
  {
    group: "Workspace",
    items: [
      { label: "Dashboard", href: "/dashboard" },
      { label: "Projects", href: "/projects" },
      // Videos (upgrade Phase 3) live inside their project; there is no
      // separate area to link to.
      { label: "Brand policies", href: "/policies" },
      { label: "Knowledge base", phase: "Phase 5" },
      { label: "Remediation", phase: "Phase 8" },
      { label: "Reports", phase: "Phase 10" },
    ],
  },
  { group: "System", items: [{ label: "System status", href: "/status" }] },
];

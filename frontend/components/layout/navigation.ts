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
      { label: "Videos", phase: "Phase 3" },
      { label: "Brand policies", phase: "Phase 4" },
      { label: "Knowledge base", phase: "Phase 5" },
      { label: "Remediation", phase: "Phase 8" },
      { label: "Reports", phase: "Phase 10" },
    ],
  },
  { group: "System", items: [{ label: "System status", href: "/status" }] },
];

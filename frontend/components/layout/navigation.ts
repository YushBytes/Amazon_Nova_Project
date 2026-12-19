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
      // Guideline documents (upgrade Phase 5) live in each project's
      // Knowledge tab; there is no account-wide area to link to.
      // Corrections (upgrade Phase 8) are made on a finding, in the video
      // workspace; there is no separate area to link to.
      // Reports (upgrade Phase 10) live in each project's Reports tab.
    ],
  },
  {
    group: "System",
    items: [
      { label: "Evaluation", href: "/evaluation" },
      { label: "System status", href: "/status" },
    ],
  },
];

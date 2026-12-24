/** Account-wide areas. Videos, guideline documents, corrections and reports live
 * inside their project, so they have no separate entry. */
export interface AppNavItem {
  label: string;
  href: string;
}

export const APP_NAV: ReadonlyArray<{ group: string; items: ReadonlyArray<AppNavItem> }> = [
  {
    group: "Workspace",
    items: [
      { label: "Dashboard", href: "/dashboard" },
      { label: "Projects", href: "/projects" },
      { label: "Brand policies", href: "/policies" },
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

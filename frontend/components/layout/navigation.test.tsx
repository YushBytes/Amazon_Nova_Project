import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SiteHeader } from "@/components/marketing/site-header";
import { AppNav } from "./app-nav";
import { APP_NAV } from "./navigation";

vi.mock("next/navigation", () => ({ usePathname: () => "/status" }));

describe("AppNav", () => {
  it("marks the current page", () => {
    render(<AppNav />);
    expect(screen.getByRole("link", { name: "System status" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("renders unbuilt areas as plain text with their phase, never as links", () => {
    render(<AppNav />);
    const nav = screen.getByRole("navigation", { name: "Application" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([
      "Dashboard",
      "Projects",
      "Brand policies",
      "Evaluation",
      "System status",
    ]);
    for (const item of APP_NAV.flatMap((group) => group.items).filter((i) => !i.href)) {
      expect(within(nav).getByText(item.label)).toBeInTheDocument();
      expect(within(nav).getByText(new RegExp(`${item.phase}$`))).toBeInTheDocument();
    }
  });
});

describe("AppNav semantics", () => {
  it("labels its groups as lists, not headings that would precede the page h1", () => {
    render(<AppNav />);
    expect(screen.queryAllByRole("heading")).toEqual([]);
    expect(screen.getByRole("list", { name: "Workspace" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "System" })).toBeInTheDocument();
  });
});

describe("SiteHeader mobile menu", () => {
  it("opens a named dialog with the site links and closes on Escape", async () => {
    const user = userEvent.setup();
    render(<SiteHeader />);
    const trigger = screen.getByRole("button", { name: "Open menu" });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Menu" });
    for (const name of ["Method", "Evidence", "Architecture", "System status"]) {
      expect(
        within(dialog).getByRole("link", { name: new RegExp(`^${name}`) }),
      ).toBeInTheDocument();
    }
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("opens the source link in a new tab without exposing this page", () => {
    render(<SiteHeader />);
    const source = screen.getByRole("link", { name: /Source/ });
    expect(source).toHaveAttribute("target", "_blank");
    expect(source).toHaveAttribute("rel", "noopener noreferrer");
  });
});

import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Badge } from "./badge";
import { Button } from "./button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "./dropdown-menu";
import { IconButton } from "./icon-button";
import { Tabs, TabsContent, TabsList } from "./tabs";
import { Textarea } from "./textarea";
import { ToastProvider, useToast } from "./toast";
import { Tooltip, TooltipProvider } from "./tooltip";

describe("Tabs", () => {
  it("moves between tabs with the arrow keys", async () => {
    const user = userEvent.setup();
    render(
      <Tabs defaultValue="a">
        <TabsList
          label="Views"
          tabs={[
            { value: "a", label: "Findings" },
            { value: "b", label: "History" },
          ]}
        />
        <TabsContent value="a">Findings panel</TabsContent>
        <TabsContent value="b">History panel</TabsContent>
      </Tabs>,
    );
    expect(screen.getByRole("tablist", { name: "Views" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Findings" }));
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "History" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("History panel")).toBeVisible();
  });
});

describe("DropdownMenu", () => {
  it("opens from the keyboard and runs the chosen item", async () => {
    const user = userEvent.setup();
    const onRename = vi.fn();
    render(
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button>Actions</Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuItem onSelect={onRename}>Rename</DropdownMenuItem>
          <DropdownMenuItem destructive>Delete</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>,
    );
    screen.getByRole("button", { name: "Actions" }).focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("menu")).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "Rename" }));
    expect(onRename).toHaveBeenCalledOnce();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});

describe("IconButton and Tooltip", () => {
  it("names an icon-only button and repeats the name as a tooltip on focus", async () => {
    const user = userEvent.setup();
    render(
      <TooltipProvider>
        <IconButton label="Settings" icon={<svg />} />
      </TooltipProvider>,
    );
    const button = screen.getByRole("button", { name: "Settings" });
    await user.tab();
    expect(button).toHaveFocus();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Settings");
  });

  it("shows a tooltip for any trigger on keyboard focus", async () => {
    const user = userEvent.setup();
    render(
      <TooltipProvider>
        <Tooltip content="More detail">
          <button type="button">Info</button>
        </Tooltip>
      </TooltipProvider>,
    );
    await user.tab();
    expect(await screen.findByRole("tooltip")).toHaveTextContent("More detail");
  });
});

describe("Textarea and Badge", () => {
  it("wires a textarea like an input", () => {
    render(<Textarea label="Notes" error="Too long." />);
    expect(screen.getByLabelText("Notes")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Notes")).toHaveAccessibleDescription("Too long.");
  });

  it("renders its words", () => {
    render(<Badge tone="warning">Degraded</Badge>);
    expect(screen.getByText("Degraded")).toBeVisible();
  });
});

describe("Toast", () => {
  function Trigger({ tone }: { tone: "success" | "danger" }) {
    const toast = useToast();
    return (
      <Button onClick={() => toast({ tone, title: tone === "success" ? "Saved" : "Failed" })}>
        Notify
      </Button>
    );
  }

  afterEach(() => vi.useRealTimers());

  it("dismisses a success toast automatically", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(
      <ToastProvider>
        <Trigger tone="success" />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Notify" }));
    expect(screen.getByText("Saved")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });

  it("keeps an error toast until the user dismisses it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(
      <ToastProvider>
        <Trigger tone="danger" />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Notify" }));
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(screen.getByText("Failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Dismiss notification" }));
    expect(screen.queryByText("Failed")).not.toBeInTheDocument();
  });

  it("refuses to be used outside its provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Trigger tone="success" />)).toThrow(/inside <ToastProvider>/);
  });
});

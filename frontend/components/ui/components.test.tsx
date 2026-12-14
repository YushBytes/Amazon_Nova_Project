import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Button } from "./button";
import { Dialog, DialogContent, DialogTrigger } from "./dialog";
import { Input } from "./input";
import { EmptyState, ErrorState, UnavailableState } from "./states";
import { StatusIndicator } from "./status-indicator";

describe("Button", () => {
  it("blocks repeat activation while loading and says so", async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Save
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Save" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("defaults to type=button so it never submits a form by accident", () => {
    render(<Button>Go</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });

  it("renders a link with button styling when asChild is set", () => {
    render(
      <Button asChild>
        <a href="/status">Status</a>
      </Button>,
    );
    expect(screen.getByRole("link", { name: "Status" })).toHaveAttribute("href", "/status");
  });
});

describe("Input", () => {
  it("links its label, help and error to the control", () => {
    render(<Input label="Email" help="Work address." error="Enter an email address." />);
    const input = screen.getByLabelText("Email");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Enter an email address. Work address.");
  });

  it("is not marked invalid without an error", () => {
    render(<Input label="Name" />);
    expect(screen.getByLabelText("Name")).not.toHaveAttribute("aria-invalid");
  });
});

describe("states", () => {
  it("announces an error assertively and offers retry only when given", async () => {
    const onRetry = vi.fn();
    const { rerender } = render(
      <ErrorState title="Failed" description="Try again." onRetry={onRetry} />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Failed");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledOnce();

    rerender(<ErrorState title="Failed" description="Not retryable." />);
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("keeps empty, error and unavailable visibly distinct", () => {
    render(
      <>
        <EmptyState title="No videos yet" description="Upload one." />
        <UnavailableState title="Policies" phase="Phase 4" description="Later." />
      </>,
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText(/Not built yet · Phase 4/)).toBeInTheDocument();
  });
});

describe("StatusIndicator", () => {
  it("always carries a word, never colour alone", () => {
    render(<StatusIndicator tone="danger" label="Unreachable" />);
    expect(screen.getByText("Unreachable")).toBeVisible();
  });
});

describe("Dialog", () => {
  it("opens with a name, closes on Escape and returns focus to the trigger", async () => {
    const user = userEvent.setup();
    render(
      <Dialog>
        <DialogTrigger>Open</DialogTrigger>
        <DialogContent title="Confirm" description="Are you sure?" />
      </Dialog>,
    );
    const trigger = screen.getByRole("button", { name: "Open" });
    await user.click(trigger);
    expect(screen.getByRole("dialog", { name: "Confirm" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});

import { readFileSync } from "node:fs";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SampleReview } from "./sample-review";

it("replays the same saved run as the portfolio page, never an edited copy", () => {
  for (const [ours, theirs] of [
    ["features/sample-review/run.json", "run.json"],
    ...["original", "blur", "mask"].map((n) => [`public/sample/${n}.mp4`, `${n}.mp4`]),
  ]) {
    expect(readFileSync(ours!).equals(readFileSync(`../site/media/try/${theirs}`)), ours).toBe(
      true,
    );
  }
  expect(JSON.parse(readFileSync("features/sample-review/run.json", "utf8")).is_test_provider).toBe(
    false,
  );
});

it("says the results are saved, and shows a failed correction as failed", async () => {
  const user = userEvent.setup();
  render(<SampleReview />);
  expect(screen.getByText("These are saved results from a real run.")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Check this advert" }));
  expect(screen.getByRole("heading", { name: "4 issues to review" })).toHaveFocus();
  const list = within(screen.getByRole("list"));
  await user.click(list.getByRole("button", { name: /ZESTRA/ }));
  await user.click(screen.getByRole("button", { name: "False alarm" }));
  expect(screen.getByRole("status")).toHaveTextContent(/^Not quite/);
  await user.click(screen.getByRole("button", { name: /Next: correct/ }));
  const approve = screen.getByRole("button", { name: /Approve/ });
  expect(approve).toBeDisabled();
  await user.click(screen.getByRole("radio", { name: /^Blur/ }));
  await user.click(approve);
  expect(screen.getByRole("heading", { name: "The rival is still visible" })).toHaveFocus();
  expect(screen.getByText("Correction failed.")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Try the solid mask instead" }));
  expect(screen.getByRole("heading", { name: "The rival is no longer detected" })).toHaveFocus();
  expect(screen.getByText(/a check, not a guarantee/)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Start again" }));
  expect(screen.getByRole("heading", { name: "Know the rules" })).toHaveFocus();
});

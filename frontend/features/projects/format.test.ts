import { formatRelative } from "./format";

const NOW = Date.parse("2026-12-14T12:00:00Z");

describe("formatRelative", () => {
  it.each([
    ["2026-12-14T11:59:30Z", "just now"],
    ["2026-12-14T11:55:00Z", "5 minutes ago"],
    ["2026-12-14T09:00:00Z", "3 hours ago"],
    ["2026-12-13T12:00:00Z", "yesterday"],
  ])("%s -> %s", (iso, expected) => {
    expect(formatRelative(iso, NOW)).toBe(expected);
  });

  it("shows the date for anything older than a month", () => {
    expect(formatRelative("2026-10-01T12:00:00Z", NOW)).toMatch(/2026/);
  });
});

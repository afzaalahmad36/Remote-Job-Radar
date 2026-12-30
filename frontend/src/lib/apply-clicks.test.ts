import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  applyClicks,
  claimApplyClicks,
  clearApplyClicks,
  forgetApplyClicks,
  MAX_CLICKS,
  rememberApplyClick,
} from "./apply-clicks";

const remember = (id: string, now?: Date) =>
  rememberApplyClick({ kind: "job", id, title: `Job ${id}` }, now);
const ids = () => applyClicks().map((click) => click.id);

beforeEach(() => localStorage.clear());

describe("apply clicks", () => {
  it("keeps only the job's id, title and time, newest first", () => {
    remember("a", new Date("2026-12-01T10:00:00Z"));
    remember("b", new Date("2026-12-02T10:00:00Z"));

    expect(applyClicks()).toEqual([
      { kind: "job", id: "b", title: "Job b", at: "2026-12-02T10:00:00.000Z" },
      { kind: "job", id: "a", title: "Job a", at: "2026-12-01T10:00:00.000Z" },
    ]);
  });

  it("keeps the first time of a job that was opened again", () => {
    remember("a", new Date("2026-12-01T10:00:00Z"));
    remember("a", new Date("2026-12-05T10:00:00Z"));

    expect(applyClicks().map((click) => click.at)).toEqual(["2026-12-01T10:00:00.000Z"]);
  });

  it("keeps the newest ones when there are too many", () => {
    for (let n = 0; n <= MAX_CLICKS; n++) remember(String(n));

    expect(ids()).toHaveLength(MAX_CLICKS);
    expect(ids()[0]).toBe(String(MAX_CLICKS));
    expect(ids()).not.toContain("0");
  });

  it("forgets the answered ones, and everything when cleared", () => {
    ["a", "b", "c"].forEach((id) => remember(id));

    forgetApplyClicks(["b", "unknown"]);
    expect(ids()).toEqual(["c", "a"]);
    clearApplyClicks();
    expect(ids()).toEqual([]);
    expect(localStorage).toHaveLength(0);
  });

  it("belongs to one account", () => {
    claimApplyClicks("ann");
    remember("a");
    claimApplyClicks("ann");
    expect(ids()).toEqual(["a"]);

    claimApplyClicks("bob");
    expect(ids()).toEqual([]);
  });

  it.each(["not json", "null", "[]", '{"clicks": 3}', '{"clicks": [null, {"id": 1}]}'])(
    "reads %s as nothing remembered",
    (text) => {
      remember("a");
      localStorage.setItem(localStorage.key(0)!, text);

      expect(ids()).toEqual([]);
      remember("b");
      expect(ids()).toEqual(["b"]);
    },
  );

  it("does nothing when the browser blocks storage", () => {
    const blocked = () => {
      throw new DOMException("blocked", "SecurityError");
    };
    vi.stubGlobal("localStorage", { getItem: blocked, setItem: blocked, removeItem: blocked });

    expect(() => {
      claimApplyClicks("ann");
      remember("a");
      forgetApplyClicks(["a"]);
      clearApplyClicks();
    }).not.toThrow();
    expect(ids()).toEqual([]);
  });
});

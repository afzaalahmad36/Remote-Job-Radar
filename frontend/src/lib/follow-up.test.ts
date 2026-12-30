import { describe, expect, it } from "vitest";

import { dayFromToday, dayText, isDue } from "./follow-up";

describe("dayFromToday", () => {
  it("is the day on the user's calendar, just after and just before midnight", () => {
    expect(dayFromToday(0, new Date(2027, 0, 6, 0, 1))).toBe("2027-01-06");
    expect(dayFromToday(0, new Date(2027, 0, 6, 23, 59))).toBe("2027-01-06");
  });

  it("rolls over the month and the year", () => {
    expect(dayFromToday(7, new Date(2026, 11, 30, 12))).toBe("2027-01-06");
    expect(dayFromToday(1, new Date(2028, 1, 28, 12))).toBe("2028-02-29");
  });
});

describe("dayText", () => {
  it("names the year only when it is another one", () => {
    expect(dayText("2027-01-06", "2027-03-01")).toBe("6 Jan");
    expect(dayText("2027-01-06", "2026-12-30")).toBe("6 Jan 2027");
    expect(dayText("soon")).toBe("");
  });
});

describe("isDue", () => {
  it.each([
    ["2027-01-05", true],
    ["2027-01-06", true],
    ["2027-01-07", false],
    [null, false],
  ])("%s", (day, due) => {
    expect(isDue(day, "2027-01-06")).toBe(due);
  });
});

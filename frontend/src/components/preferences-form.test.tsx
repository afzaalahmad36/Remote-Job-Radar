import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type FormValues, type Preferences, toBody } from "@/lib/preferences";

import { PreferencesForm } from "./preferences-form";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const EMPTY: Preferences = {
  seniority_levels: [],
  remote_policies: [],
  min_salary: null,
  salary_currency: null,
  salary_period: null,
  notes: null,
};
const SAVED: Preferences = {
  seniority_levels: ["senior"],
  remote_policies: ["remote"],
  min_salary: 90000,
  salary_currency: "USD",
  salary_period: "year",
  notes: "invented note",
};

const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const fill = (label: string, value: string) =>
  fireEvent.change(field(label), { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

async function open(stored: Preferences = EMPTY) {
  fetchMock.mockResolvedValueOnce(json(200, stored));
  render(<PreferencesForm />);
  await screen.findByRole("button", { name: "Save preferences" });
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("PreferencesForm", () => {
  it("shows what is stored", async () => {
    await open(SAVED);

    expect(field("Senior").checked).toBe(true);
    expect(field("Junior").checked).toBe(false);
    expect(field("Remote").checked).toBe(true);
    expect(field("Amount").value).toBe("90000");
    expect(field("Currency").value).toBe("USD");
    expect(field("Period").value).toBe("year");
    expect(field("Notes").value).toBe("invented note");
  });

  it("sends everything, and shows what the API stored", async () => {
    await open();
    fireEvent.click(field("Senior"));
    fireEvent.click(field("Hybrid"));
    fill("Amount", "5000");
    fill("Currency", "eur");
    fill("Period", "month");
    fill("Notes", "write to a@example.com");
    fetchMock.mockResolvedValueOnce(json(200, { ...SAVED, notes: "write to [email]" }));

    save();

    expect(await screen.findByText(/Preferences saved/)).toBeDefined();
    const [url, init] = fetchMock.mock.calls[1]!;
    expect(url).toBe("/api/v1/preferences");
    expect(init?.method).toBe("PUT");
    expect(JSON.parse(String(init?.body))).toEqual({
      seniority_levels: ["senior"],
      remote_policies: ["hybrid"],
      min_salary: 5000,
      salary_currency: "EUR",
      salary_period: "month",
      notes: "write to a@example.com",
    });
    expect(field("Notes").value).toBe("write to [email]");
  });

  it("does not send a form it knows is wrong", async () => {
    await open();
    fill("Amount", "5000");

    save();

    expect(screen.getByRole("alert").textContent).toContain("together");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("says when the API refuses, and keeps what was typed", async () => {
    await open();
    fill("Notes", "invented");
    fetchMock.mockResolvedValueOnce(json(422, { code: "invalid_input" }));

    save();

    expect((await screen.findByRole("alert")).textContent).toContain("Check the values");
    expect(field("Notes").value).toBe("invented");
  });

  it("shows no form when the stored values could not be read", async () => {
    // Saving an empty form would erase them.
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    render(<PreferencesForm />);

    await screen.findByRole("alert");
    expect(screen.queryByRole("button", { name: "Save preferences" })).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeDefined();
  });
});

describe("toBody", () => {
  const empty: FormValues = {
    seniority: [],
    remote: [],
    salary: "",
    currency: "",
    period: "",
    notes: "   ",
  };
  const salary = { salary: "100", currency: "USD", period: "year" as const };

  it("clears what is left empty", () => {
    expect(toBody(empty)).toEqual({ body: { ...EMPTY } });
  });

  it.each([
    [{ salary: "100" }, "together"],
    [{ currency: "USD" }, "together"],
    [{ ...salary, period: "" as const }, "together"],
    [{ ...salary, salary: "0" }, "above zero"],
    [{ ...salary, salary: "90,000" }, "without separators"],
    [{ ...salary, salary: "1.5" }, "whole number"],
    [{ ...salary, salary: "-5" }, "whole number"],
    [{ ...salary, salary: "1000000001" }, "whole number"],
    [{ ...salary, currency: "US" }, "3-letter"],
    [{ ...salary, currency: "U$D" }, "3-letter"],
  ])("refuses %j", (changes, words) => {
    const made = toBody({ ...empty, ...changes });

    expect("problem" in made && made.problem).toContain(words);
  });
});

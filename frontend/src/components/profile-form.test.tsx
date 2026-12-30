// The person here is invented.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FIELDS, type FieldName, GROUPS, type Profile, toBody, toForm } from "@/lib/profile";

import { ProfileForm } from "./profile-form";
import { YourDetails } from "./your-details";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const writeText = vi.fn<(text: string) => Promise<void>>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const EMPTY: Profile = {
  full_name: null,
  email: null,
  phone: null,
  location: null,
  linkedin_url: null,
  github_url: null,
  portfolio_url: null,
  introduction: null,
  notice_period: null,
  salary_expectation: null,
  work_permit: null,
  projects: [],
  updated_at: null,
};
const SAVED: Profile = {
  ...EMPTY,
  full_name: "Alex Example",
  phone: "+44 20 7946 0000",
  introduction: "I build web apps.\n\nMostly with Python.",
  updated_at: "2026-12-01T09:30:00Z",
};

const field = (label: string) => screen.getByRole<HTMLInputElement>("textbox", { name: label });
const fill = (label: string, value: string) =>
  fireEvent.change(field(label), { target: { value } });
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const click = (name: string) => fireEvent.click(button(name));

async function open(stored: Profile = SAVED) {
  fetchMock.mockResolvedValueOnce(json(200, stored));
  render(<ProfileForm />);
  await screen.findByRole("button", { name: "Save details" });
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  writeText.mockReset();
  writeText.mockResolvedValue(undefined);
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("navigator", { clipboard: { writeText } });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProfileForm", () => {
  it("shows what is stored, and has nothing to save yet", async () => {
    await open();

    expect(field("Full name").value).toBe("Alex Example");
    expect(field("Short introduction").value).toBe(SAVED.introduction);
    expect(field("GitHub").value).toBe("");
    expect(button("Save details").disabled).toBe(true);
  });

  it("sends every field, and shows what the API stored", async () => {
    await open();
    fill("LinkedIn", " linkedin.com/in/alex ");
    fill("Phone", " ");
    const stored = { ...SAVED, phone: null, linkedin_url: "https://linkedin.com/in/alex" };
    fetchMock.mockResolvedValueOnce(json(200, stored));

    click("Save details");

    expect(await screen.findByText("Saved your details.")).toBeDefined();
    const [url, init] = fetchMock.mock.calls[1]!;
    expect(`${init?.method} ${url}`).toBe("PUT /api/v1/profile");
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
    expect({ ...body, updated_at: SAVED.updated_at }).toEqual({
      ...SAVED,
      phone: null,
      linkedin_url: "linkedin.com/in/alex",
    });
    expect(body).not.toHaveProperty("updated_at");
    expect(field("LinkedIn").value).toBe("https://linkedin.com/in/alex");
    expect(button("Save details").disabled).toBe(true);
  });

  it("names the field that is wrong, moves to it and sends nothing", async () => {
    await open();
    fill("GitHub", "alex");

    click("Save details");

    expect(screen.getByRole("alert").textContent).toBe(
      "Check GitHub: it should look like https://example.com.",
    );
    expect(document.activeElement).toBe(field("GitHub"));
    expect(field("GitHub").getAttribute("aria-invalid")).toBe("true");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    [422, "invalid_input", "Your details could not be saved. Check the email, the links and the projects."],
    [502, "api_unavailable", "The service is not available right now. Try again shortly."],
  ])("says so after a %i and keeps what was typed", async (status, code, text) => {
    await open();
    fill("Location", "Leeds, UK");
    fetchMock.mockResolvedValueOnce(json(status, { code }));

    click("Save details");

    expect((await screen.findByRole("alert")).textContent).toBe(text);
    expect(field("Location").value).toBe("Leeds, UK");
    expect(button("Save details").disabled).toBe(false);
  });

  it("offers no form when the details could not be loaded: saving would erase them", async () => {
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    render(<ProfileForm />);

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Save details" })).toBeNull();
  });

  it("deletes only after a second click, and then is empty", async () => {
    await open();
    click("Delete my details");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    click("Yes, delete them");

    expect(await screen.findByText("Your details were deleted.")).toBeDefined();
    expect(fetchMock.mock.calls[1]![1]?.method).toBe("DELETE");
    expect(field("Full name").value).toBe("");
    expect(screen.queryByRole("button", { name: "Delete my details" })).toBeNull();
  });

  it("offers no delete before anything was saved", async () => {
    await open(EMPTY);

    expect(screen.queryByRole("button", { name: "Delete my details" })).toBeNull();
  });

  it("sends a lost session to sign in", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));

    render(<ProfileForm />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });
});

describe("projects", () => {
  const RADAR = {
    name: "Radar",
    description: "Finds jobs.",
    skills: ["Python", "PostgreSQL"],
    url: "https://radar.example.com",
  };
  const SHOP = { name: "Shop", description: "A web shop.", skills: [], url: null };
  const inputs = (number: number) =>
    within(screen.getByRole("group", { name: `Project ${number}` }));
  const type = (number: number, label: string, value: string) =>
    fireEvent.change(inputs(number).getByRole("textbox", { name: label }), { target: { value } });
  const sent = () =>
    (JSON.parse(String(fetchMock.mock.calls[1]![1]?.body)) as { projects: unknown }).projects;

  it("sends a new project with the rest and shows it as stored", async () => {
    await open();
    click("Add a project");
    expect(document.activeElement).toBe(inputs(1).getByRole("textbox", { name: "Name" }));
    type(1, "Name", " Radar ");
    type(1, "Description", "Finds\njobs.");
    type(1, "Skills", "Python, postgres,, python");
    type(1, "Link (optional)", "radar.example.com");
    fetchMock.mockResolvedValueOnce(json(200, { ...SAVED, projects: [RADAR] }));

    click("Save details");

    expect(await screen.findByText("Saved your details.")).toBeDefined();
    expect(sent()).toEqual([
      {
        name: "Radar",
        description: "Finds jobs.",
        skills: ["Python", "postgres"],
        url: "radar.example.com",
      },
    ]);
    const skills = inputs(1).getByRole<HTMLInputElement>("textbox", { name: "Skills" });
    expect(skills.value).toBe("Python, PostgreSQL");
    expect(button("Save details").disabled).toBe(true);
  });

  it("keeps the saved projects when another field is saved", async () => {
    await open({ ...SAVED, projects: [RADAR, SHOP] });
    fill("Phone", "555 0100");
    fetchMock.mockResolvedValueOnce(json(200, { ...SAVED, projects: [RADAR, SHOP] }));

    click("Save details");

    await screen.findByText("Saved your details.");
    expect(sent()).toEqual([RADAR, SHOP]);
  });

  it("moves one up and removes one, and saves that only on Save", async () => {
    await open({ ...SAVED, projects: [RADAR, SHOP] });
    click("Move project 2 up");
    click("Remove project 2");
    expect(document.activeElement).toBe(button("Add a project"));
    expect(screen.getByText("Not saved yet.")).toBeDefined();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fetchMock.mockResolvedValueOnce(json(200, { ...SAVED, projects: [SHOP] }));

    click("Save details");

    await screen.findByText("Saved your details.");
    expect(sent()).toEqual([SHOP]);
  });

  it("has nothing to save for a card that was only added", async () => {
    await open();
    click("Add a project");

    expect(button("Save details").disabled).toBe(true);
  });

  it.each([
    ["Name", " ", "Project 2 needs a name."],
    ["Description", "", "Project 2 needs a description."],
    ["Name", "x".repeat(101), "Project 2 has a name that is too long: at most 100 characters."],
    [
      "Description",
      "x".repeat(301),
      "Project 2 has a description that is too long: at most 300 characters, and it has 301.",
    ],
    [
      "Skills",
      Array.from({ length: 21 }, (_, i) => `s${i}`).join(","),
      "Project 2 can name at most 20 skills.",
    ],
    [
      "Skills",
      "x".repeat(51),
      "Project 2 has a skill over 50 characters. Put commas between skills.",
    ],
    [
      "Link (optional)",
      "javascript:alert(1)",
      "Project 2 has a link to check: it should look like https://example.com.",
    ],
  ])("names a wrong %s, moves to it and sends nothing", async (label, value, text) => {
    await open({ ...SAVED, projects: [RADAR, { ...SHOP, url: "https://shop.example.com" }] });
    type(2, label, value);

    click("Save details");

    expect(screen.getByRole("alert").textContent).toBe(text);
    const wrong = inputs(2).getByRole("textbox", { name: label });
    expect(document.activeElement).toBe(wrong);
    expect(wrong.getAttribute("aria-invalid")).toBe("true");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("stops at 10", async () => {
    await open({ ...SAVED, projects: Array.from({ length: 10 }, () => SHOP) });
    click("Add a project");

    expect(screen.getByText("10 is the most you can save.")).toBeDefined();
    expect(screen.queryByRole("group", { name: "Project 11" })).toBeNull();
  });
});

describe("copying", () => {
  it("copies one value exactly and says so; an empty field cannot be copied", async () => {
    await open();

    click("Copy Short introduction");

    expect(await screen.findByText("Short introduction copied")).toBeDefined();
    expect(writeText.mock.calls).toEqual([[SAVED.introduction]]);
    expect(button("Copy GitHub").disabled).toBe(true);
  });

  it("says when the browser refused", async () => {
    writeText.mockRejectedValueOnce(new Error("refused"));
    await open();

    click("Copy Phone");

    expect(await screen.findByText("Not copied: select the text instead")).toBeDefined();
  });
});

describe("YourDetails", () => {
  it("loads nothing until it is opened, then lists only the filled fields", async () => {
    render(<YourDetails />);
    expect(fetchMock).not.toHaveBeenCalled();
    fetchMock.mockResolvedValueOnce(json(200, SAVED));

    click("Show your details");

    const list = await screen.findByRole("list");
    expect([...list.children].map((row) => row.querySelector("p")?.textContent)).toEqual([
      "Full name",
      "Phone",
      "Short introduction",
    ]);
    click("Copy Phone");
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("+44 20 7946 0000"));
    expect(screen.getByRole("link", { name: "Edit your details" }).getAttribute("href")).toBe(
      "/details",
    );
  });

  it("points to the page when nothing is saved", async () => {
    render(<YourDetails />);
    fetchMock.mockResolvedValueOnce(json(200, EMPTY));

    click("Show your details");

    expect(await screen.findByRole("link", { name: "Add your details" })).toBeDefined();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("says when they cannot be loaded, and opening again retries", async () => {
    render(<YourDetails />);
    fetchMock
      .mockResolvedValueOnce(json(502, { code: "api_unavailable" }))
      .mockResolvedValueOnce(json(200, SAVED));
    click("Show your details");
    expect(await screen.findByRole("alert")).toBeDefined();

    click("Hide your details");
    click("Show your details");

    expect(await screen.findByText("Alex Example")).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("toBody", () => {
  const body = (changes: Partial<Record<FieldName, string>>) =>
    toBody({ ...toForm(EMPTY), ...changes });

  it("shows every field in exactly one group", () => {
    const shown = GROUPS.flatMap(({ names }) => names);
    expect([...shown].sort()).toEqual(Object.keys(FIELDS).sort());
  });

  it.each([
    [{ email: "alex@example" }, "email"],
    [{ email: "a@example.com, b@example.com" }, "email"],
    [{ linkedin_url: "javascript:alert(1)" }, "linkedin_url"],
    [{ linkedin_url: "ftp://example.com/a" }, "linkedin_url"],
    [{ portfolio_url: "https://bank.example@evil.example" }, "portfolio_url"],
    [{ portfolio_url: "example.com/a b" }, "portfolio_url"],
    [{ introduction: "x".repeat(2_001) }, "introduction"],
    [{ phone: "5".repeat(51) }, "phone"],
  ] as const)("refuses %j", (changes, wrong) => {
    expect(body(changes)).toMatchObject({ field: wrong });
  });

  it("takes ordinary values", () => {
    const made = body({
      email: "alex+jobs@mail.example.com",
      github_url: "github.com/alex",
      portfolio_url: "http://example.com:8080/a?b=1",
      introduction: "x".repeat(2_000),
    });
    expect(made).toHaveProperty("body");
  });
});

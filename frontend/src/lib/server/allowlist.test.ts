// @vitest-environment node
import { describe, expect, it } from "vitest";

import { FORWARD_RULES, forwardTarget } from "./allowlist";

const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const query = (text: string) => new URLSearchParams(text);
const forwardPath = (method: string, segments: string[], search?: URLSearchParams) =>
  forwardTarget(method, segments, search)?.path ?? null;

describe("forwardPath", () => {
  it("allows exactly these calls", () => {
    // A new rule must be added here on purpose.
    expect(FORWARD_RULES.map((rule) => `${rule.method} ${rule.path}`)).toEqual([
      "GET /api/v1/users/me",
      "GET /api/v1/matches",
      "GET /api/v1/matches/status",
      "GET /api/v1/matches/{job_id}",
      "POST /api/v1/matches/rescore",
      "GET /api/v1/cv",
      "PUT /api/v1/cv",
      "DELETE /api/v1/cv",
      "GET /api/v1/cv/skills",
      "PUT /api/v1/cv/skills",
      "GET /api/v1/preferences",
      "PUT /api/v1/preferences",
      "GET /api/v1/profile",
      "PUT /api/v1/profile",
      "DELETE /api/v1/profile",
      "GET /api/v1/sources",
      "POST /api/v1/sources",
      "GET /api/v1/sources/{source_id}",
      "PATCH /api/v1/sources/{source_id}",
      "DELETE /api/v1/sources/{source_id}",
      "POST /api/v1/sources/{source_id}/sync",
      "GET /api/v1/jobs",
      "POST /api/v1/jobs/{job_id}/extract",
      "GET /api/v1/applications",
      "POST /api/v1/applications",
      "GET /api/v1/applications/{application_id}",
      "PATCH /api/v1/applications/{application_id}",
      "DELETE /api/v1/applications/{application_id}",
      "POST /api/v1/applications/{application_id}/draft",
    ]);
    expect(forwardPath("GET", ["users", "me"])).toBe("/api/v1/users/me");
    expect(forwardPath("GET", ["matches"])).toBe("/api/v1/matches");
    expect(forwardPath("GET", ["matches", "status"])).toBe("/api/v1/matches/status");
    expect(forwardPath("POST", ["matches", "rescore"])).toBe("/api/v1/matches/rescore");
  });

  it.each([
    ["POST", ["users", "me"]],
    // Account changes end the session, so they have routes of their own (app/api/account).
    ["POST", ["users", "me", "password"]],
    ["DELETE", ["users", "me"]],
    ["GET", ["users"]],
    ["GET", ["users", "me", "extra"]],
    ["GET", ["users", "me", ""]],
    ["GET", ["Users", "me"]],
    ["GET", ["users/me"]],
    ["POST", ["auth", "login"]],
    ["POST", ["auth", "refresh"]],
    ["POST", ["cv"]],
    ["DELETE", ["preferences"]],
    ["GET", []],
    ["POST", ["matches"]],
    ["DELETE", ["matches", ID]],
    ["POST", ["matches", ID]],
    ["GET", ["matches", "rescore"]],
    ["PUT", ["sources", ID]],
    ["PATCH", ["sources"]],
    ["DELETE", ["sources"]],
    ["GET", ["sources", ID, "sync"]],
    ["DELETE", ["jobs", ID]],
    ["GET", ["jobs", ID]],
    ["GET", ["health"]],
  ])("refuses %s %j", (method, segments) => {
    expect(forwardPath(method, segments)).toBeNull();
  });

  it("shows the API's sentence for a limit on exactly the two calls that can hit one", () => {
    const withSentence = FORWARD_RULES.filter((rule) =>
      rule.body?.apiMessages?.includes("quota_exceeded"),
    ).map((rule) => `${rule.method} ${rule.path}`);

    expect(withSentence).toEqual(["POST /api/v1/sources", "POST /api/v1/applications"]);
  });

  it("accepts a UUID where the path has a parameter, in either letter case", () => {
    for (const id of [ID, ID.toUpperCase()]) {
      expect(forwardPath("GET", ["matches", id])).toBe(`/api/v1/matches/${id}`);
    }
  });

  it.each([
    "",
    ".",
    "..",
    "1",
    `${ID}x`,
    `x${ID}`,
    `${ID}\n`,
    `${ID}?limit=1`,
    "%2e%2e",
    "..%2f..%2fauth",
    `${ID}/..`,
  ])("refuses %j as a parameter", (value) => {
    expect(forwardPath("GET", ["matches", value])).toBeNull();
  });
});

describe("source and job paths", () => {
  it("take an id only as a UUID", () => {
    expect(forwardPath("PATCH", ["sources", ID])).toBe(`/api/v1/sources/${ID}`);
    expect(forwardPath("POST", ["sources", ID, "sync"])).toBe(`/api/v1/sources/${ID}/sync`);
    expect(forwardPath("POST", ["jobs", ID, "extract"])).toBe(`/api/v1/jobs/${ID}/extract`);
    for (const bad of ["..", "1", `${ID}x`]) {
      expect(forwardPath("DELETE", ["sources", bad])).toBeNull();
      expect(forwardPath("POST", ["sources", bad, "sync"])).toBeNull();
      expect(forwardPath("POST", ["jobs", bad, "extract"])).toBeNull();
    }
  });
});

describe("application paths", () => {
  it("take an id only as a UUID, and pass on only the listed query", () => {
    expect(forwardPath("GET", ["applications", ID])).toBe(`/api/v1/applications/${ID}`);
    expect(forwardPath("POST", ["applications", ID, "draft"])).toBe(
      `/api/v1/applications/${ID}/draft`,
    );
    expect(
      forwardPath("GET", ["applications"], query("due_by=2027-01-06&status=applied&limit=100&offset=0&x=1")),
    ).toBe("/api/v1/applications?status=applied&due_by=2027-01-06&limit=100&offset=0");
    for (const bad of ["..", "1", `${ID}x`, "draft"]) {
      expect(forwardPath("GET", ["applications", bad])).toBeNull();
      expect(forwardPath("PATCH", ["applications", bad])).toBeNull();
      expect(forwardPath("DELETE", ["applications", bad])).toBeNull();
      expect(forwardPath("POST", ["applications", bad, "draft"])).toBeNull();
    }
  });

  it("refuse every call the dashboard does not need", () => {
    expect(forwardPath("PUT", ["applications", ID])).toBeNull();
    expect(forwardPath("DELETE", ["applications"])).toBeNull();
    expect(forwardPath("PATCH", ["applications"])).toBeNull();
    expect(forwardPath("GET", ["applications", ID, "draft"])).toBeNull();
    expect(forwardPath("POST", ["applications", ID, "send"])).toBeNull();
  });
});

describe("request bodies", () => {
  it("are taken by exactly these calls, with these limits", () => {
    const taking = FORWARD_RULES.filter((rule) => rule.body).map(
      (rule) => `${rule.method} ${rule.path} ${rule.body!.maxBytes}`,
    );

    expect(taking).toEqual([
      "PUT /api/v1/cv 2097152",
      "PUT /api/v1/cv/skills 32768",
      "PUT /api/v1/preferences 32768",
      "PUT /api/v1/profile 163840",
      "POST /api/v1/sources 32768",
      "PATCH /api/v1/sources/{source_id} 32768",
      "POST /api/v1/applications 32768",
      "PATCH /api/v1/applications/{application_id} 98304",
    ]);
  });

  it("let the API's message through for CV upload errors and for limits only", () => {
    // A new entry here must be a code whose message the API builds from fixed phrases.
    const withMessages = FORWARD_RULES.filter((rule) => rule.body?.apiMessages);

    expect(withMessages.map((rule) => [rule.method, rule.path, rule.body!.apiMessages])).toEqual([
      ["PUT", "/api/v1/cv", ["cv_too_large", "cv_unsupported_type", "cv_unreadable", "cv_busy"]],
      ["POST", "/api/v1/sources", ["quota_exceeded"]],
      ["POST", "/api/v1/applications", ["quota_exceeded"]],
    ]);
  });
});

describe("forwarded query", () => {
  it("passes on the listed parameters only", () => {
    const search = query("min_score=60&limit=20&offset=40&include_filtered=true&source_id=x&a=1");


    expect(forwardPath("GET", ["matches"], search)).toBe(
      "/api/v1/matches?limit=20&offset=40&min_score=60&include_filtered=true&source_id=x",
    );
  });

  it("takes a repeated parameter once", () => {
    expect(forwardPath("GET", ["matches"], query("limit=5&limit=100"))).toBe(
      "/api/v1/matches?limit=5",
    );
  });

  it("encodes a value, so it cannot add a parameter or change the path", () => {
    const search = new URLSearchParams({ min_score: "1&source_id=x#/../auth" });

    expect(forwardPath("GET", ["matches"], search)).toBe(
      "/api/v1/matches?min_score=1%26source_id%3Dx%23%2F..%2Fauth",
    );
  });

  it("drops the whole query where a rule lists none", () => {
    expect(forwardPath("GET", ["users", "me"], query("limit=1"))).toBe("/api/v1/users/me");
    expect(forwardPath("POST", ["matches", "rescore"], query("x=1"))).toBe(
      "/api/v1/matches/rescore",
    );
  });
});

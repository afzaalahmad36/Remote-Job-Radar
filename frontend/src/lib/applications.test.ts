import { describe, expect, it } from "vitest";

import {
  type Application,
  describeEvent,
  draftText,
  eventTime,
  groupByStatus,
  mailtoLink,
  postOf,
  STATUS_LABEL,
  STATUS_ORDER,
  truncationNote,
} from "./applications";

function card(id: string, status: Application["status"]): Application {
  return { id, status } as Application; // only what the grouping reads
}

describe("statuses", () => {
  it("run from first contact to the end, one column each", () => {
    expect(STATUS_ORDER).toEqual([
      "shortlisted",
      "applied",
      "replied",
      "interview",
      "offer",
      "rejected",
    ]);
    expect(STATUS_ORDER.map((status) => STATUS_LABEL[status])).toEqual([
      "Shortlisted",
      "Applied",
      "Replied",
      "Interview",
      "Offer",
      "Rejected",
    ]);
  });
});

describe("groupByStatus", () => {
  it("gives every status a column, even an empty one, and keeps the API's order", () => {
    const columns = groupByStatus([card("a", "applied"), card("b", "offer"), card("c", "applied")]);

    expect(Object.keys(columns)).toEqual(STATUS_ORDER);
    expect(columns.applied.map((c) => c.id)).toEqual(["a", "c"]);
    expect(columns.offer.map((c) => c.id)).toEqual(["b"]);
    expect(columns.shortlisted).toEqual([]);
  });

  it("handles no applications", () => {
    expect(Object.values(groupByStatus([])).every((column) => column.length === 0)).toBe(true);
  });
});

describe("truncationNote", () => {
  it("is empty while everything is shown", () => {
    expect(truncationNote(12, 12)).toBeNull();
    expect(truncationNote(0, 0)).toBeNull();
  });

  it("says how many are shown of how many", () => {
    expect(truncationNote(100, 130)).toBe(
      "Showing the 100 most recently changed of 130 applications.",
    );
  });
});

describe("draftText", () => {
  it("puts the subject on the first line and the body after a blank line", () => {
    expect(draftText({ subject: "Application: Dev", body: "Hello,\n\nBye" })).toBe(
      "Subject: Application: Dev\n\nHello,\n\nBye",
    );
  });
});

describe("mailtoLink", () => {
  const parts = (link: string) => new URLSearchParams(link.slice(link.indexOf("?") + 1));

  it("takes the subject from the first line and the rest as the body", () => {
    const link = mailtoLink("jobs@acme.example", "Subject: Application: Dev\n\nHello,\nBye")!;

    expect(link.startsWith("mailto:jobs@acme.example?subject=")).toBe(true);
    expect(parts(link).get("subject")).toBe("Application: Dev");
    expect(parts(link).get("body")).toBe("Hello,\r\nBye");
  });

  it("puts the whole text in the body when it has no subject line", () => {
    const link = mailtoLink("jobs@acme.example", "Hello")!;

    expect(parts(link).has("subject")).toBe(false);
    expect(parts(link).get("body")).toBe("Hello");
  });

  it("cannot be made to add a recipient or a header from the text", () => {
    const link = mailtoLink("jobs@acme.example", "Subject: a&bcc=x@evil.example\n\n&cc=y#z")!;

    expect([...parts(link).keys()]).toEqual(["subject", "body"]);
    expect(link).not.toContain("&bcc=");
    expect(link).not.toContain("#");
  });

  it.each([null, "", "a@b.example?bcc=x@evil.example", "a@b.example, c@d.example", "not mail"])(
    "offers no link for the address %j",
    (address) => {
      expect(mailtoLink(address, "Hello")).toBeNull();
    },
  );
});

describe("describeEvent", () => {
  const at = "2026-12-01T09:30:00Z";

  it("words the first event as the start of tracking", () => {
    expect(describeEvent({ from_status: null, to_status: "shortlisted", created_at: at })).toBe(
      "Started tracking as Shortlisted",
    );
  });

  it("words a move with both statuses", () => {
    expect(describeEvent({ from_status: "applied", to_status: "interview", created_at: at })).toBe(
      "Moved from Applied to Interview",
    );
  });
});

describe("eventTime", () => {
  it("is shown in UTC", () => {
    expect(eventTime("2026-12-01T09:30:00Z")).toBe("1 Dec 2026, 09:30 UTC");
  });

  it("is empty for something that is not a date", () => {
    expect(eventTime("soon")).toBe("");
  });
});

describe("postOf", () => {
  const snapshot = {
    title: "Old title",
    company: "Old Co",
    apply_url: null,
    post_url: "https://example.com/post",
    apply_email: "old@example.com",
    source_name: "Invented feed",
  };
  const job = { title: "New title", company: null, apply_url: null, apply_email: null };

  it("prefers the job while it exists, even where the copy says more", () => {
    const post = postOf({ job: job as Application["job"], snapshot });

    expect(post).toMatchObject({ title: "New title", company: null, applyEmail: null });
    expect(post.deleted).toBeNull();
  });

  it("uses the copy once the job is gone", () => {
    expect(postOf({ job: null, snapshot })).toMatchObject({
      title: "Old title",
      company: "Old Co",
      applyEmail: "old@example.com",
      postUrl: "https://example.com/post",
      deleted: "Post deleted, from Invented feed",
    });
  });

  it("says something sensible with neither a title nor a feed name", () => {
    const empty = { ...snapshot, title: null, source_name: null };

    expect(postOf({ job: null, snapshot: empty })).toMatchObject({
      title: "Untitled job",
      deleted: "Post deleted",
    });
  });
});

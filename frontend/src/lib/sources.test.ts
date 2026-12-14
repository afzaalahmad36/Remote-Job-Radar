import { describe, expect, it } from "vitest";

import { JOB_LIMIT_PREFIX, leftPostsOut } from "./sources";

describe("leftPostsOut", () => {
  it("recognises the notice the API writes when the limit of stored posts is reached", () => {
    const notice = "Job limit reached (5000). New posts are not stored: delete a source to make room.";

    expect(leftPostsOut({ last_error: notice })).toBe(true);
  });

  it.each([null, "", "Timed out", "HTTP 404", "The job limit was reached", "job limit reached"])(
    "does not take %j for it",
    (last_error) => {
      expect(leftPostsOut({ last_error })).toBe(false);
    },
  );

  it("matches only the start, so a feed's own error cannot pass as the notice by containing it", () => {
    expect(leftPostsOut({ last_error: `HTTP 500. ${JOB_LIMIT_PREFIX}` })).toBe(false);
  });
});

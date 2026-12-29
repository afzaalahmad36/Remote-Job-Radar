// All links here are invented.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ApplyLinks } from "./apply-links";

const POST = "https://news.example.com/item?id=1";
const NAME = "View original post";

afterEach(cleanup);

describe("the link to the original post", () => {
  it("is offered when the post gives no way to apply", () => {
    render(<ApplyLinks url={null} email={null} postUrl={POST} />);

    const links = screen.getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([NAME]);
    expect(links[0]!.getAttribute("href")).toBe(POST);
    expect(links[0]!.getAttribute("rel")).toBe("noopener noreferrer");
    expect(links[0]!.title).toBe("news.example.com");
  });

  it("comes after the ways to apply", () => {
    render(<ApplyLinks url="https://example.com/apply" email="a@example.com" postUrl={POST} />);

    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Apply on example.com",
      "Email a@example.com",
      NAME,
    ]);
  });

  it("is left out when the apply link already opens that page", () => {
    const tracked = "https://example.com/1?utm_source=rss";
    render(<ApplyLinks url={tracked} email={null} postUrl="https://example.com/1" />);

    const links = screen.getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(["Apply on example.com"]);
    expect(links[0]!.getAttribute("href")).toBe(tracked); // only the comparison ignores tracking
  });

  it.each([null, "", "javascript:alert(1)", "https://bank.example@evil.example/"])(
    "is not offered for %j",
    (postUrl) => {
      render(<ApplyLinks url={null} email={null} postUrl={postUrl} />);

      expect(screen.queryByRole("link")).toBeNull();
    },
  );
});

// All links here are invented.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApplyLinks } from "./apply-links";

const POST = "https://news.example.com/item?id=1";
const NAME = "View original post";

const onApply = vi.fn();

afterEach(() => {
  cleanup();
  onApply.mockReset();
});

describe("the link to the original post", () => {
  it("is offered when the post gives no way to apply", () => {
    render(<ApplyLinks url={null} email={null} postUrl={POST} onApply={onApply} />);

    const links = screen.getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([NAME]);
    expect(links[0]!.getAttribute("href")).toBe(POST);
    expect(links[0]!.getAttribute("rel")).toBe("noopener noreferrer");
    expect(links[0]!.title).toBe("news.example.com");
  });

  it("comes after the ways to apply", () => {
    render(<ApplyLinks url="https://example.com/apply" email="a@example.com" postUrl={POST} onApply={onApply} />);

    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Apply on example.com",
      "Email a@example.com",
      NAME,
    ]);
  });

  it("is left out when the apply link already opens that page", () => {
    const tracked = "https://example.com/1?utm_source=rss";
    render(<ApplyLinks url={tracked} email={null} postUrl="https://example.com/1" onApply={onApply} />);

    const links = screen.getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(["Apply on example.com"]);
    expect(links[0]!.getAttribute("href")).toBe(tracked); // only the comparison ignores tracking
  });

  it.each([null, "", "javascript:alert(1)", "https://bank.example@evil.example/"])(
    "is not offered for %j",
    (postUrl) => {
      render(<ApplyLinks url={null} email={null} postUrl={postUrl} onApply={onApply} />);

      expect(screen.queryByRole("link")).toBeNull();
    },
  );
});

describe("onApply", () => {
  const names = (links: HTMLElement[]) => links.map((link) => link.textContent);

  it("is told when the apply link or the email is opened, but not the original post", () => {
    render(
      <ApplyLinks
        url="https://example.com/apply"
        email="a@example.com"
        postUrl={POST}
        onApply={onApply}
      />,
    );
    const links = screen.getAllByRole("link");
    expect(names(links)).toEqual(["Apply on example.com", "Email a@example.com", NAME]);

    const counts = links.map((link) => {
      fireEvent.click(link);
      return onApply.mock.calls.length;
    });

    expect(counts).toEqual([1, 2, 2]);
  });

  it("is told about the original post when that is the only way to apply", () => {
    render(<ApplyLinks url={null} email={null} postUrl={POST} onApply={onApply} />);

    fireEvent.click(screen.getByRole("link"));

    expect(onApply).toHaveBeenCalledTimes(1);
  });

  it("counts the middle button, which opens a tab, but not the right one", () => {
    render(<ApplyLinks url={POST} email={null} postUrl={null} onApply={onApply} />);
    const auxClick = (button: number) =>
      fireEvent(
        screen.getByRole("link"),
        new MouseEvent("auxclick", { bubbles: true, cancelable: true, button }),
      );

    auxClick(2);
    expect(onApply).not.toHaveBeenCalled();
    auxClick(1);
    expect(onApply).toHaveBeenCalledTimes(1);
  });
});

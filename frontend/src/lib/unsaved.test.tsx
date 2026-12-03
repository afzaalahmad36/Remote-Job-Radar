import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { confirmLeave, LEAVE_QUESTION, useLeaveWarning } from "./unsaved";

const confirm = vi.fn<(question: string) => boolean>();
const followed = vi.fn(); // what a link's own handler would do (Next navigates there)

function Editor({ unsaved }: { unsaved: boolean }) {
  useLeaveWarning(unsaved);
  return null;
}

function Page({ editors }: { editors: boolean[] }) {
  const link = (name: string, href: string, extra: Record<string, string> = {}) => (
    <a
      href={href}
      {...extra}
      onClick={(event) => {
        followed(name, event.defaultPrevented);
        event.preventDefault(); // jsdom cannot navigate
      }}
    >
      {name}
    </a>
  );
  return (
    <>
      {editors.map((unsaved, index) => (
        <Editor key={index} unsaved={unsaved} />
      ))}
      {link("board", "/applications")}
      {link("here", "#notes")}
      {link("mail", "mailto:jobs@acme.example")}
      {link("elsewhere", "https://example.com/apply")}
      {link("new tab", "/jobs", { target: "_blank" })}
    </>
  );
}

/** Whether the browser would be told to warn before this page unloads. */
function unloadIsHeld(): boolean {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

const click = (name: string, init: MouseEventInit = {}) =>
  fireEvent.click(screen.getByRole("link", { name }), init);

beforeEach(() => {
  confirm.mockReset();
  followed.mockReset();
  vi.stubGlobal("confirm", confirm);
});
afterEach(cleanup);

describe("with nothing unsaved", () => {
  it("warns about nothing", () => {
    render(<Page editors={[false, false]} />);

    click("board");

    expect(unloadIsHeld()).toBe(false);
    expect(confirmLeave()).toBe(true);
    expect(confirm).not.toHaveBeenCalled();
    expect(followed).toHaveBeenCalledWith("board", false);
  });
});

describe("with unsaved text", () => {
  it("holds a reload or a closed tab", () => {
    render(<Page editors={[true]} />);

    expect(unloadIsHeld()).toBe(true);
  });

  it("keeps the user on the page when they say no, once even with two editors", () => {
    render(<Page editors={[true, true]} />);
    confirm.mockReturnValue(false);

    click("board");

    expect(confirm).toHaveBeenCalledTimes(1);
    expect(confirm).toHaveBeenCalledWith(LEAVE_QUESTION);
    expect(followed).not.toHaveBeenCalled(); // the link never heard of the click
  });

  it("lets the user leave when they say yes", () => {
    render(<Page editors={[true]} />);
    confirm.mockReturnValue(true);

    click("board");

    expect(followed).toHaveBeenCalledWith("board", false);
  });

  it.each(["here", "mail", "elsewhere", "new tab"])("does not ask for the %s link", (name) => {
    render(<Page editors={[true]} />);

    click(name);

    expect(confirm).not.toHaveBeenCalled();
    expect(followed).toHaveBeenCalledWith(name, false);
  });

  it.each([{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }])(
    "does not ask when the link opens elsewhere (%j)",
    (keys) => {
      render(<Page editors={[true]} />);

      click("board", keys);

      expect(confirm).not.toHaveBeenCalled();
    },
  );

  it("goes on warning while one of two editors is still unsaved", () => {
    const { rerender } = render(<Page editors={[true, true]} />);

    rerender(<Page editors={[false, true]} />);
    expect(unloadIsHeld()).toBe(true);

    rerender(<Page editors={[false, false]} />);
    expect(unloadIsHeld()).toBe(false);
  });

  it("stops warning once the page is gone", () => {
    render(<Page editors={[true]} />);

    cleanup();

    expect(unloadIsHeld()).toBe(false);
    expect(confirmLeave()).toBe(true);
  });
});

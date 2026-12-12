import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useCustomCursor } from "../hooks/useCustomCursor";

function CursorHarness() {
  const { dotRef, ringRef } = useCustomCursor();
  return (
    <>
      <div className="cursor-dot" ref={dotRef} />
      <div className="cursor-ring" ref={ringRef}><span className="cursor-ring-circle" /></div>
      <a href="/live">Live route</a>
    </>
  );
}

function useMediaPreferences(reducedMotion = false, finePointer = true) {
  const originalMatchMedia = window.matchMedia;
  vi.spyOn(window, "matchMedia").mockImplementation((query) => {
    const mediaQuery = originalMatchMedia(query);
    Object.defineProperty(mediaQuery, "matches", {
      configurable: true,
      value: (finePointer && query.includes("hover: hover")) || (reducedMotion && query.includes("prefers-reduced-motion")),
    });
    return mediaQuery;
  });
}

function firePointerEvent(
  target: Element | Window,
  type: "pointermove" | "pointerdown" | "pointerup",
  init: { pointerType?: string; clientX?: number; clientY?: number } = {},
) {
  const event = new Event(type, { bubbles: true });
  Object.entries(init).forEach(([key, value]) => {
    Object.defineProperty(event, key, { value });
  });
  fireEvent(target, event);
}

afterEach(() => {
  document.body.classList.remove("cursor-visible", "cursor-hover", "cursor-down");
  vi.restoreAllMocks();
});

describe("useCustomCursor", () => {
  it("uses the original pointer tracking and hover states, then cleans up listeners", () => {
    useMediaPreferences();
    const removeListener = vi.spyOn(window, "removeEventListener");
    const { unmount } = render(<CursorHarness />);
    const link = screen.getByRole("link", { name: "Live route" });

    firePointerEvent(link, "pointermove", { pointerType: "mouse", clientX: 80, clientY: 120 });
    expect(document.body).toHaveClass("cursor-visible", "cursor-hover");
    expect(document.querySelector(".cursor-dot")).toHaveStyle({ transform: "translate3d(80px, 120px, 0)" });

    firePointerEvent(link, "pointerdown", { pointerType: "mouse" });
    expect(document.body).toHaveClass("cursor-down");
    firePointerEvent(window, "pointerup", { pointerType: "mouse" });
    expect(document.body).not.toHaveClass("cursor-down");

    unmount();
    expect(removeListener).toHaveBeenCalledWith("pointermove", expect.any(Function));
    expect(removeListener).toHaveBeenCalledWith("pointerdown", expect.any(Function));
    expect(removeListener).toHaveBeenCalledWith("pointerup", expect.any(Function));
    expect(document.body).not.toHaveClass("cursor-visible", "cursor-hover", "cursor-down");
  });

  it("keeps the cursor responsive without a trailing animation for reduced motion", () => {
    useMediaPreferences(true);
    render(<CursorHarness />);
    firePointerEvent(screen.getByRole("link", { name: "Live route" }), "pointermove", {
      pointerType: "mouse",
      clientX: 25,
      clientY: 40,
    });

    expect(document.querySelector(".cursor-ring")).toHaveStyle({ transform: "translate3d(25px, 40px, 0)" });
    expect(document.body).toHaveClass("cursor-visible");
  });

  it("does not register the custom cursor on touch-only devices", () => {
    useMediaPreferences(false, false);
    const addListener = vi.spyOn(window, "addEventListener");
    render(<CursorHarness />);

    firePointerEvent(screen.getByRole("link", { name: "Live route" }), "pointermove", {
      pointerType: "touch",
      clientX: 25,
      clientY: 40,
    });

    expect(addListener).not.toHaveBeenCalledWith("pointermove", expect.any(Function), expect.anything());
    expect(document.body).not.toHaveClass("cursor-visible");
  });
});

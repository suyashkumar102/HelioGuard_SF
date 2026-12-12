import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import EarthDaylight from "../features/replay/EarthDaylight";
import { createDaylightGlobe } from "../features/replay/daylightGlobe";

const start = Date.parse("2020-01-01T12:00:20Z");
const next = start + 60 * 60 * 1000;
const createGlobe = vi.mocked(createDaylightGlobe);

beforeEach(() => {
  createGlobe.mockReset();
});

describe("EarthDaylight", () => {
  it("shows the globe by default, follows the replay cursor and releases it on unmount", async () => {
    const scene = { setTime: vi.fn(), resetView: vi.fn(), destroy: vi.fn() };
    createGlobe.mockResolvedValue(scene);
    const view = render(<EarthDaylight cursorMs={start} />);
    expect(screen.getByRole("group", { name: "Interactive Earth daylight globe" })).toBeVisible();
    await screen.findByRole("button", { name: "Reset view" });
    expect(scene.setTime).toHaveBeenLastCalledWith(start);

    view.rerender(<EarthDaylight cursorMs={next} />);
    expect(scene.setTime).toHaveBeenLastCalledWith(next);
    expect(screen.getByText("01 Jan 2020 13:00:20 UTC")).toBeInTheDocument();
    expect(createGlobe).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Reset view" }));
    expect(scene.resetView).toHaveBeenLastCalledWith(next);

    view.unmount();
    await waitFor(() => expect(scene.destroy).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("group", { name: "Interactive Earth daylight globe" })).not.toBeInTheDocument();
  });

  it("switches the preview to the selected replay time without recreating Cesium", async () => {
    const scene = { setTime: vi.fn(), resetView: vi.fn(), destroy: vi.fn() };
    createGlobe.mockResolvedValue(scene);
    const view = render(<EarthDaylight cursorMs={null} />);
    expect(screen.getByRole("heading", { name: "Earth daylight preview" })).toBeVisible();
    await screen.findByRole("button", { name: "Reset view" });
    view.rerender(<EarthDaylight cursorMs={start} />);
    expect(screen.getByRole("heading", { name: "Earth daylight" })).toBeVisible();
    expect(scene.setTime).toHaveBeenLastCalledWith(start);
    expect(createGlobe).toHaveBeenCalledTimes(1);
  });

  it("allows a retry when the browser cannot initialize the globe", async () => {
    createGlobe.mockRejectedValueOnce(new Error("No WebGL"));
    createGlobe.mockResolvedValueOnce({ setTime: vi.fn(), resetView: vi.fn(), destroy: vi.fn() });
    render(<EarthDaylight cursorMs={start} />);
    expect(await screen.findByRole("img", { name: /Daylight map/ })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("button", { name: "Reset view" }, { timeout: 3000 });
    expect(screen.queryByRole("img", { name: /Daylight map/ })).toBeNull();
    expect(createGlobe).toHaveBeenCalledTimes(2);
  });
});

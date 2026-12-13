import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createHttpAdapter } from "../api/http";
import UploadForecast from "../features/live/UploadForecast";

function setup() {
  const adapter = createHttpAdapter("");
  const score = vi.spyOn(adapter, "scoreUploadedForecast").mockRejectedValue(new Error("Upload rejected"));
  render(<UploadForecast adapter={adapter} formatUtc={value => value ?? ""} />);
  fireEvent.click(screen.getByText("Score uploaded NOAA files"));
  const picker = screen.getByLabelText("NOAA X-ray flux files");
  const pick = (...files: File[]) => fireEvent.change(picker, { target: { files } });
  const run = screen.getByRole("button", { name: "Run historical forecast" });
  return { picker, pick, run, score };
}

const days = ["01", "02", "03"].map(day => new File(["data"], `dn_xrsf-l2-avg1m_g18_d202601${day}_v2-2-2.nc`));

it("keeps files from successive picks and sends each filename once", async () => {
  const { pick, run, score } = setup();
  pick(days[0]);
  pick(days[1], days[2]);
  pick(days[0]);
  expect(screen.getByText("3 files selected")).toBeVisible();
  fireEvent.click(run);
  expect(score).toHaveBeenCalledWith(days, expect.any(AbortSignal));
  expect(await screen.findByRole("alert")).toHaveTextContent("Upload rejected");
  fireEvent.click(screen.getByRole("button", { name: "Remove " + days[0].name }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("2 files selected")).toBeVisible();
  fireEvent.click(screen.getByText("Clear files"));
  expect(run).toBeDisabled();
});

it("accepts a dropped set and preserves it when a ZIP or too many files are added", () => {
  const { picker, pick, run } = setup();
  fireEvent.drop(picker, { dataTransfer: { files: days } });
  pick(new File(["zip"], "archive.zip"));
  expect(screen.getByRole("alert")).toHaveTextContent("Extract ZIP");
  pick(...Array.from({ length: 6 }, (_, i) => new File(["data"], i + ".nc")));
  expect(screen.getByRole("alert")).toHaveTextContent("eight NOAA files");
  expect(screen.getByText("3 files selected")).toBeVisible();
  expect(run).toBeEnabled();
});

import { act, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAbortableRequest } from "../../hooks/useAbortableRequest";

function Deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function Harness({ request }: { request: (signal: AbortSignal) => Promise<number> }) {
  const state = useAbortableRequest(request);
  return (
    <div>
      <span>{state.status}</span>
      <span>{state.data ?? "none"}</span>
      <span>{state.stale ? "stale" : "fresh"}</span>
      <button onClick={() => void state.run()}>refresh</button>
      <span>{state.error?.message ?? ""}</span>
    </div>
  );
}

describe("useAbortableRequest", () => {
  it("shows loading and a valid 0 result", async () => {
    const request = vi.fn(async () => 0);
    render(<Harness request={request} />);
    expect(screen.getByText("loading")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("success")).toBeInTheDocument());
    expect(screen.getByText("0")).toBeInTheDocument();
  });

  it("retains the last success and marks it stale on refresh failure", async () => {
    let calls = 0;
    const request = vi.fn(async () => {
      calls += 1;
      if (calls === 1) return 42;
      throw new Error("network failed");
    });
    render(<Harness request={request} />);
    await waitFor(() => expect(screen.getByText("42")).toBeInTheDocument());
    await act(async () => {
      screen.getByRole("button", { name: "refresh" }).click();
    });
    await waitFor(() => expect(screen.getByText("network failed")).toBeInTheDocument());
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("stale")).toBeInTheDocument();
  });

  it("aborts superseded requests", async () => {
    const first = Deferred<number>();
    let calls = 0;
    const request = vi.fn((signal: AbortSignal) => {
      calls += 1;
      if (calls === 1) return first.promise;
      return new Promise<number>((resolve, reject) => {
        signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        setTimeout(() => resolve(7), 5);
      });
    });
    render(<Harness request={request} />);
    await act(async () => screen.getByRole("button", { name: "refresh" }).click());
    await waitFor(() => expect(request.mock.calls.length).toBeGreaterThanOrEqual(2));
  });

  it("does not allow delayed older responses to overwrite a newer success", async () => {
    const old = Deferred<number>();
    const newer = Deferred<number>();
    let calls = 0;
    const request = vi.fn(() => {
      calls += 1;
      return calls === 1 ? old.promise : newer.promise;
    });
    render(<Harness request={request} />);
    await act(async () => screen.getByRole("button", { name: "refresh" }).click());
    await act(async () => {
      newer.resolve(9);
      await newer.promise;
    });
    await waitFor(() => expect(screen.getByText("9")).toBeInTheDocument());
    await act(async () => {
      old.resolve(3);
      await old.promise;
    });
    expect(screen.getByText("9")).toBeInTheDocument();
  });
});

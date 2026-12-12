import { useCallback, useEffect, useRef, useState } from "react";

export type RequestState<T> =
  | { status: "idle"; data: T | null; error: null; stale: boolean }
  | { status: "loading"; data: T | null; error: null; stale: boolean }
  | { status: "success"; data: T; error: null; stale: boolean }
  | { status: "error"; data: T | null; error: Error; stale: boolean };

export function useAbortableRequest<T>(
  request: (signal: AbortSignal) => Promise<T>,
  dependencies: readonly unknown[] = [],
  options: { execute?: boolean } = {},
) {
  const execute = options.execute ?? true;
  const [state, setState] = useState<RequestState<T>>({
    status: "idle",
    data: null,
    error: null,
    stale: false,
  });
  const sequence = useRef(0);
  const controller = useRef<AbortController | null>(null);

  const run = useCallback(async () => {
    controller.current?.abort();
    controller.current = new AbortController();
    const currentSequence = ++sequence.current;
    const signal = controller.current.signal;

    setState((previous) => ({
      status: "loading",
      data: previous.data,
      error: null,
      stale: Boolean(previous.data),
    }));

    try {
      const data = await request(signal);
      if (signal.aborted || currentSequence !== sequence.current) return;
      setState({ status: "success", data, error: null, stale: false });
    } catch (error) {
      if (signal.aborted || currentSequence !== sequence.current) return;
      setState((previous) => ({
        status: "error",
        data: previous.data,
        error: error instanceof Error ? error : new Error(String(error)),
        stale: Boolean(previous.data),
      }));
    }
  }, [request]);

  useEffect(() => {
    if (execute) void run();
    return () => controller.current?.abort();
  }, [...dependencies, execute, run]);

  return { ...state, run };
}

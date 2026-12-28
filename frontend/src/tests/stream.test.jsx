import { renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { abortStream, useSSE } from "../hooks/useSSE.js";

const encoder = new TextEncoder();
const frame = (delta) => encoder.encode(`event: token\ndata: {"delta":"${delta}"}\n\n`);

afterEach(() => vi.unstubAllGlobals());

it("delivers nothing after the stream was ended, and reports no error", async () => {
  let source;
  const body = new globalThis.ReadableStream({ start: (c) => (source = c) });
  vi.stubGlobal("fetch", async () => new globalThis.Response(body, { status: 200 }));
  const { result } = renderHook(() => useSSE());
  const onToken = vi.fn();
  const onError = vi.fn();
  const running = result.current.connect("/chat", {}, { onToken, onError });

  source.enqueue(frame("a"));
  await vi.waitFor(() => expect(onToken).toHaveBeenCalledWith("a"));
  abortStream();
  source.enqueue(frame("b"));
  source.close();
  await running;

  expect(onToken).toHaveBeenCalledTimes(1);
  expect(onError).not.toHaveBeenCalled();
});

it("reports a stream that stops without finishing", async () => {
  vi.stubGlobal("fetch", async () => new globalThis.Response(frame("a"), { status: 200 }));
  const { result } = renderHook(() => useSSE());
  const onError = vi.fn();
  await result.current.connect("/chat", {}, { onError });
  expect(onError).toHaveBeenCalledOnce();
});

import { useCallback } from "react";

import { openSSE } from "../utils/sse.js";

// One answer at a time for the whole app, so a page that did not start the stream can still end it.
let current = null;

/** Ends the running answer, if any. None of its handlers are called afterwards. */
export function abortStream() {
  current?.abort();
  current = null;
}

/**
 * Returns { connect }. connect(url, body, handlers).
 * handlers: { onToken, onGuardrail, onCitation, onContextChip, onLowConfidence,
 *             onClarifyingQuestion, onDone, onError, onRetry }
 */
export function useSSE() {
  const connect = useCallback(async (url, body, handlers) => {
    abortStream();
    const controller = new AbortController();
    current = controller;
    let finished = false;
    try {
      await openSSE(url, {
        body,
        signal: controller.signal,
        onRetry: handlers.onRetry,
        onEvent: ({ event, data }) => {
          if (controller.signal.aborted) return;
          switch (event) {
            case "token":
              handlers.onToken?.(data.delta);
              break;
            case "guardrail":
              handlers.onGuardrail?.(data);
              break;
            case "citation":
              handlers.onCitation?.(data);
              break;
            case "context_chip":
              handlers.onContextChip?.(data);
              break;
            case "low_confidence":
              handlers.onLowConfidence?.(data);
              break;
            case "clarifying_question":
              handlers.onClarifyingQuestion?.(data);
              break;
            case "done":
              finished = true;
              handlers.onDone?.(data);
              break;
            case "error":
              finished = true;
              handlers.onError?.(data);
              break;
            default:
              break;
          }
        },
        onError: (err) => {
          finished = true;
          handlers.onError?.(err);
        },
      });
      if (!finished && !controller.signal.aborted) {
        handlers.onError?.({ message: "The answer stream ended unexpectedly. Please try again." });
      }
    } catch (err) {
      if (err.name !== "AbortError" && !controller.signal.aborted) {
        handlers.onError?.({ message: "The connection was lost. Please check your internet and try again." });
      }
    }
  }, []);

  return { connect };
}

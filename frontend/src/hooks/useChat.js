import { useCallback } from "react";
import { useDispatch, useSelector } from "react-redux";

import { endpoints } from "../api/endpoints.js";
import {
  appendAssistantChunk,
  appendUserMessage,
  clearMessages,
  clearRetryState,
  finishAssistantMessage,
  listSessions,
  loadSession,
  setRetryState,
  setSession,
  stopAssistantMessage,
  setStreamError,
  startStream,
  updateAssistantMessage,
} from "../store/chatSlice.js";
import { recordDecision } from "../store/guardrailSlice.js";
import { abortStream, useSSE } from "./useSSE.js";

export function useChat() {
  const dispatch = useDispatch();
  const { connect } = useSSE();
  const { messages, activeSessionId, error, retryState, streaming } = useSelector((s) => s.chat);

  const send = useCallback(
    (text, { onGuardrail, onClarifyingQuestion } = {}) => {
      if (!text.trim()) return;
      dispatch(startStream());
      dispatch(appendUserMessage(text));

      // The server adds the season and weather from the saved location itself.
      const payload = { message: text };
      if (activeSessionId) payload.session_id = activeSessionId;

      connect(endpoints.chat.chat, payload, {
        onToken: (delta) => {
          dispatch(clearRetryState());
          dispatch(appendAssistantChunk(delta));
        },
        onGuardrail: (decision) => {
          dispatch(recordDecision(decision));
          dispatch(updateAssistantMessage({ guardrail: decision }));
          onGuardrail?.(decision);
        },
        onCitation: (data) => dispatch(updateAssistantMessage({ citations: data.sources })),
        onContextChip: (data) => dispatch(updateAssistantMessage({ context_chip: data.chip })),
        onLowConfidence: () => dispatch(updateAssistantMessage({ low_confidence: true })),
        onClarifyingQuestion: (data) => {
          dispatch(updateAssistantMessage({ clarifying_question: data.question }));
          onClarifyingQuestion?.(data);
        },
        onDone: (data) => {
          if (data?.session_id && !activeSessionId) dispatch(setSession(data.session_id));
          dispatch(
            finishAssistantMessage({
              blocked: data?.blocked,
              block_reason: data?.reason_code,
              low_confidence: data?.low_confidence,
              guardrail: data?.guardrail,
              context_chip: data?.context_chip,
              clarifying_question: data?.clarifying_question,
              cautions: data?.cautions,
              question: text,
            })
          );
          dispatch(listSessions());
        },
        onError: (err) => dispatch(setStreamError(err.message || "Stream failed")),
        onRetry: (info) => dispatch(setRetryState(info)),
      });
    },
    [connect, dispatch, activeSessionId]
  );

  const stop = useCallback(() => {
    abortStream();
    dispatch(stopAssistantMessage());
    dispatch(listSessions());
  }, [dispatch]);

  // An answer still arriving belongs to the conversation being left, so end it first.
  const openSession = useCallback(
    (id) => {
      abortStream();
      dispatch(loadSession(id));
    },
    [dispatch]
  );
  const newChat = useCallback(() => {
    abortStream();
    dispatch(clearMessages());
  }, [dispatch]);

  return { messages, streaming, error, retryState, send, stop, openSession, newChat };
}

import { useId, useState } from "react";

import { CitationMarker } from "./CitationMarker.jsx";
import { InteractionCautions } from "./InteractionCautions.jsx";
import { SourceCitation } from "./SourceCitation.jsx";
import { normalizeMarkdown, renderInline } from "../../utils/formatText.jsx";
import { parseCitations } from "../../utils/parseCitations.js";

const BLOCKED_TEXT = {
  low_relevance: "I couldn't find anything in my sources that answers this, so I'd rather not guess.",
  default: "I can't answer this one safely. Please check with a qualified practitioner.",
};

export function MessageBubble({ message }) {
  const scope = useId();
  const [openSource, setOpenSource] = useState(null);
  const isUser = message.role === "user";
  const showCitations = !isUser && !message.streaming && message.citations?.length > 0;
  const known = new Set((message.citations || []).map((c) => c.id));
  // A marker without a source behind it is not a citation, so it is left out rather than shown as one.
  const segments = showCitations
    ? parseCitations(normalizeMarkdown(message.content)).filter((seg) => seg.type !== "citation" || known.has(seg.id))
    : null;

  if (!isUser && !message.content && !message.streaming) {
    // A turn that produced no answer text: refused by the safety layer, or a clarifying question.
    const text = message.clarifying_question
      ? message.clarifying_question
      : message.blocked
        ? BLOCKED_TEXT[message.block_reason] || BLOCKED_TEXT.default
        : null;
    if (!text) return null;
    return (
      <div className="flex justify-start">
        <div className="max-w-[80%] rounded-2xl rounded-bl-md border border-line bg-white px-4 py-3 text-sm italic leading-relaxed text-text-muted shadow-soft sm:max-w-[75%]">
          {text}
        </div>
      </div>
    );
  }

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[80%] px-4 py-3 text-sm leading-relaxed sm:max-w-[75%] ${
          isUser
            ? "rounded-2xl rounded-br-md bg-brand text-white shadow-sm"
            : message.low_confidence
              ? "rounded-2xl rounded-bl-md border border-amber-200 bg-amber-50/80 text-text"
              : "rounded-2xl rounded-bl-md border border-line bg-white text-text shadow-soft"
        }`}
      >
        <div className="whitespace-pre-wrap">
          {isUser
            ? message.content
            : segments
              ? segments.map((seg, i) =>
                  seg.type === "citation" ? (
                    <CitationMarker
                      key={i}
                      id={seg.id}
                      citation={message.citations.find((c) => c.id === seg.id)}
                      onOpenSource={setOpenSource}
                    />
                  ) : (
                    <span key={i}>{renderInline(seg.value, `s${i}`)}</span>
                  )
                )
              : renderInline(normalizeMarkdown(message.content))}
        </div>
        {message.streaming && (
          <span className="ml-0.5 inline-block animate-pulse text-brand">|</span>
        )}
        {message.low_confidence && !message.streaming && (
          <div className="mt-2.5 border-t border-amber-200/60 pt-2 text-xs text-amber-700">
            The sources found only partly support this answer. Please check them before relying on it.
          </div>
        )}
        {message.interrupted && !message.streaming && (
          <div className="mt-2.5 border-t border-amber-200/60 pt-2 text-xs text-amber-700">
            This answer was cut off, so advice or warnings may be missing. Ask again for the full answer.
          </div>
        )}
        {message.context_chip && !message.streaming && (
          <div className="mt-2">
            <span className="inline-flex items-center rounded-full bg-brand/10 px-2.5 py-0.5 text-[10px] font-medium text-brand">
              {message.context_chip}
            </span>
          </div>
        )}
        {!message.streaming && <InteractionCautions cautions={message.cautions} />}
        {message.citations?.length > 0 && (
          <SourceCitation sources={message.citations} scope={scope} openId={openSource} onToggle={setOpenSource} />
        )}
      </div>
    </div>
  );
}

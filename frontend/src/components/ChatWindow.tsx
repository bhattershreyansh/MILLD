import { useId, useState, type FormEvent } from "react";
import type { ChatMessage } from "../types";

interface ChatWindowProps {
  messages: ChatMessage[];
  loading: boolean;
  error: string | null;
  onSend: (text: string) => void;
  onRetry: (() => void) | null;
}

const SAMPLE_PROMPTS = [
  "How much protein is in MILLD atta?",
  "How long does delivery usually take?",
  "My packet arrived torn",
];

function isSafeHttpUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function renderAssistantReply(message: ChatMessage) {
  const parts = [];
  let cursor = 0;
  const formatting = /\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\(([^\s)]+)\)/g;

  for (const match of message.content.matchAll(formatting)) {
    const [markup, bold, label, url] = match;
    const index = match.index;
    parts.push(message.content.slice(cursor, index));

    if (bold) {
      parts.push(<strong key={index}>{bold}</strong>);
    } else if (isSafeHttpUrl(url) && message.sources?.some((source) => source.url === url)) {
      parts.push(
        <a key={index} href={url} target="_blank" rel="noopener noreferrer" className="underline">
          {label}
        </a>,
      );
    } else {
      parts.push(label);
    }
    cursor = index + markup.length;
  }

  parts.push(message.content.slice(cursor));
  return parts;
}

export function ChatWindow({
  messages,
  loading,
  error,
  onSend,
  onRetry,
}: ChatWindowProps) {
  const [input, setInput] = useState("");
  const inputId = useId();

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading) return;
    setInput("");
    onSend(trimmed);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-white">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-6">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center py-8 text-center">
            <h2 className="text-lg font-semibold text-[#2C221E]">
              Welcome to MILLD Support
            </h2>
            <p className="mt-1 max-w-md text-sm text-[#6B5B53]">
              Ask about MILLD high-protein atta, nutrition, shipping, or report
              an issue with your order.
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {SAMPLE_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={loading}
                  onClick={() => onSend(prompt)}
                  className="rounded-full border border-[#DFD3C3] bg-[#FAF7F2] px-3.5 py-1.5 text-xs font-medium text-[#4A3A33] transition hover:border-[#C98A2C] hover:bg-[#F3ECE1] disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${
                msg.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-[#2C221E] text-white"
                    : "border border-[#EDE5D9] bg-[#FAF7F2] text-[#2C221E]"
                }`}
              >
                <p className="whitespace-pre-wrap">
                  {msg.role === "assistant" ? renderAssistantReply(msg) : msg.content}
                </p>

                {msg.sources && msg.sources.length > 0 && (
                  <div className="mt-2.5 border-t border-[#E6DDD0] pt-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-[#7A6A62]">
                      Sources
                    </p>
                    <ul className="mt-1 space-y-1">
                      {msg.sources
                        .filter((s) => isSafeHttpUrl(s.url))
                        .map((s) => (
                          <li key={s.url}>
                            <a
                              href={s.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-xs text-[#A56A14] underline hover:text-[#7E4F0B]"
                            >
                              {s.title || s.url}
                            </a>
                          </li>
                        ))}
                    </ul>
                  </div>
                )}

                {msg.complaints && msg.complaints.length > 0 && (
                  <div className="mt-2.5 space-y-1.5 border-t border-[#E6DDD0] pt-2">
                    {msg.complaints.map((c) => (
                      <div
                        key={c.id}
                        className="rounded-lg border border-[#E2D6C4] bg-white px-2.5 py-1.5 text-xs"
                      >
                        <span className="font-semibold text-[#2C221E]">
                          {c.status === "registered" ? `Ticket ${c.id.slice(0, 8)}` : "Complaint registration"}
                        </span>{" "}
                        · <span className="capitalize">{c.category.replace("_", " ")}</span>{" "}
                        ·{" "}
                        <span
                          className={
                            c.status === "registered"
                              ? "font-medium text-emerald-700"
                              : "font-medium text-amber-700"
                          }
                        >
                          {c.status === "registered" ? "registered" : "unconfirmed"}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))
        )}

        {loading && (
          <div className="flex justify-start">
            <div className="rounded-2xl border border-[#EDE5D9] bg-[#FAF7F2] px-4 py-2.5 text-sm text-[#6B5B53]">
              Thinking…
            </div>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center justify-between border-t border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700"
        >
          <span>{error}</span>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="ml-3 rounded border border-red-300 bg-white px-2.5 py-1 font-medium text-red-700 hover:bg-red-100"
            >
              Retry
            </button>
          )}
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="flex items-center gap-2 border-t border-[#E6DDD0] bg-white p-3 sm:p-4"
      >
        <label htmlFor={inputId} className="sr-only">
          Message
        </label>
        <input
          id={inputId}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about MILLD atta or report an issue..."
          maxLength={2000}
          disabled={loading}
          className="min-w-0 flex-1 rounded-xl border border-[#D8CBB8] bg-[#FAF7F2] px-3.5 py-2.5 text-sm text-[#2C221E] placeholder-[#8E7D74] focus:border-[#C98A2C] focus:outline-none disabled:opacity-60"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="rounded-xl bg-[#C98A2C] px-4 py-2.5 text-sm font-medium text-white transition hover:bg-[#B27720] disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </div>
  );
}

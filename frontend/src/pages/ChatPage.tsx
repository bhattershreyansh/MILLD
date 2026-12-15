import { useState } from "react";
import { sendChatMessage } from "../api/client";
import { ChatWindow } from "../components/ChatWindow";
import type { ChatMessage } from "../types";

interface ChatPageProps {
  onNavigate: (path: string) => void;
}

export function ChatPage({ onNavigate }: ChatPageProps) {
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingRetry, setPendingRetry] = useState<{
    text: string;
    clientMessageId: string;
  } | null>(null);

  const dispatchMessage = async (text: string, clientMessageId: string, appendUser: boolean) => {
    setError(null);
    setLoading(true);
    if (appendUser) {
      setMessages((prev) => [
        ...prev,
        { id: clientMessageId, role: "user", content: text },
      ]);
    }

    try {
      const res = await sendChatMessage({
        conversation_id: conversationId,
        message: text,
        client_message_id: clientMessageId,
      });
      setConversationId(res.conversation_id);
      setPendingRetry(null);
      setMessages((prev) => [
        ...prev,
        {
          id: `${clientMessageId}-reply`,
          role: "assistant",
          content: res.message,
          sources: res.sources,
          complaints: res.complaints,
        },
      ]);
    } catch (err) {
      setPendingRetry({ text, clientMessageId });
      setError(err instanceof Error ? err.message : "Could not reach support assistant.");
    } finally {
      setLoading(false);
    }
  };

  const handleSend = (text: string) => {
    const clientMessageId = crypto.randomUUID();
    void dispatchMessage(text, clientMessageId, true);
  };

  const handleRetry = () => {
    if (!pendingRetry || loading) return;
    void dispatchMessage(pendingRetry.text, pendingRetry.clientMessageId, false);
  };

  const handleNewChat = () => {
    setConversationId(null);
    setMessages([]);
    setError(null);
    setPendingRetry(null);
  };

  return (
    <main className="flex h-dvh w-full flex-col overflow-hidden">
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-[#E6DDD0] bg-[#FBF7ED] px-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-2 sm:gap-4">
          <img
            src="/milld-logo.png"
            width={260}
            height={124}
            alt="MILLD High Protein Atta"
            className="h-auto w-24 shrink-0 sm:w-32"
          />
          <h1 className="text-sm font-semibold leading-tight text-[#2C221E] sm:text-lg">
            Customer Support
          </h1>
        </div>
        <div className="flex shrink-0 items-center gap-1 sm:gap-2">
          <button
            type="button"
            onClick={handleNewChat}
            className="rounded-lg border border-[#D8CBB8] bg-white px-3 py-1.5 text-xs font-medium text-[#2C221E] hover:bg-[#F3ECE1]"
          >
            New Chat
          </button>
          <a
            href="/admin"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/admin");
            }}
            className="rounded-lg border border-transparent px-2.5 py-1.5 text-xs font-medium text-[#7A6A62] hover:bg-[#EDE5D9] hover:text-[#2C221E]"
          >
            Admin
          </a>
        </div>
      </header>

      <ChatWindow
        messages={messages}
        loading={loading}
        error={error}
        onSend={handleSend}
        onRetry={pendingRetry ? handleRetry : null}
      />
    </main>
  );
}

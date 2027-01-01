"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Bot,
  Loader2,
  SendHorizontal,
  User,
} from "lucide-react";
import { type Citation, streamChatQuestion } from "@/lib/api";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status?: string;
  citations?: Citation[];
  foundInDocs?: boolean;
  error?: boolean;
  streaming?: boolean;
}

const STARTER_PROMPTS = [
  "O que causa o erro ERR-4092 e como resolver?",
  "Como funcionam as férias na empresa?",
  "Qual é o SLA de primeira resposta para P1?",
];

export function ChatPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const sendQuestion = async (rawQuestion: string) => {
    const question = rawQuestion.trim();
    if (!question || isStreaming) return;

    const userMsgId = crypto.randomUUID();
    const assistantMsgId = crypto.randomUUID();

    setInput("");
    setIsStreaming(true);

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: question },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        status: "Conectando ao servidor...",
        streaming: true,
      },
    ]);

    try {
      await streamChatQuestion(question, {
        onStatus: (statusText) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId ? { ...m, status: statusText } : m
            )
          );
        },
        onFinal: (payload) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? {
                    ...m,
                    content: payload.answer,
                    citations: payload.citations,
                    foundInDocs: payload.found_in_docs,
                    status: undefined,
                    streaming: false,
                  }
                : m
            )
          );
        },
        onError: (errorText) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? {
                    ...m,
                    content: errorText,
                    error: true,
                    status: undefined,
                    streaming: false,
                  }
                : m
            )
          );
        },
      });
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                content:
                  err instanceof Error
                    ? err.message
                    : "Falha ao conectar com o servidor.",
                error: true,
                status: undefined,
                streaming: false,
              }
            : m
        )
      );
    } finally {
      setIsStreaming(false);
    }
  };

  return (
    <main className="flex min-h-[70vh] flex-1 flex-col bg-zinc-50 lg:h-screen">
      {/* Mensagens */}
      <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
        <div className="mx-auto max-w-3xl space-y-5">
          {messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-700">
                <Bot className="h-6 w-6" />
              </div>
              <h2 className="text-lg font-semibold text-zinc-900">
                Pergunte sobre seus documentos
              </h2>
              <p className="mt-1 max-w-md text-sm text-zinc-500">
                Faça uma pergunta e acompanhe em tempo real a busca híbrida,
                geração e validação de citações via SSE.
              </p>

              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => void sendQuestion(prompt)}
                    className="rounded-full border border-zinc-200 bg-white px-3.5 py-2 text-xs font-medium text-zinc-700 shadow-2xs transition-colors hover:border-emerald-300 hover:bg-emerald-50/50 hover:text-emerald-800"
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
                className={`flex gap-3 ${
                  msg.role === "user" ? "justify-end" : "justify-start"
                }`}
              >
                {msg.role === "assistant" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-200 bg-white text-emerald-700">
                    <Bot className="h-4 w-4" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.role === "user"
                      ? "bg-zinc-900 text-white"
                      : msg.error
                        ? "border border-red-200 bg-red-50 text-red-800"
                        : "border border-zinc-200 bg-white text-zinc-800 shadow-2xs"
                  }`}
                >
                  {msg.streaming && msg.status ? (
                    <div className="flex items-center gap-2 text-xs font-medium text-zinc-500">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-600" />
                      <span>{msg.status}</span>
                    </div>
                  ) : (
                    <>
                      {msg.error && (
                        <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold">
                          <AlertCircle className="h-3.5 w-3.5" />
                          <span>Erro</span>
                        </div>
                      )}
                      <p className="whitespace-pre-wrap">{msg.content}</p>

                      {msg.citations && msg.citations.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-1.5 border-t border-zinc-100 pt-2.5">
                          {msg.citations.map((cit, idx) => (
                            <span
                              key={`${cit.doc_id}-${cit.page_number}-${idx}`}
                              className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800"
                            >
                              <BookOpen className="h-3 w-3" />
                              {cit.doc_id} · pág. {cit.page_number}
                            </span>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>

                {msg.role === "user" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-zinc-200 text-zinc-700">
                    <User className="h-4 w-4" />
                  </div>
                )}
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Input */}
      <div className="border-t border-zinc-200 bg-white px-4 py-4 sm:px-8">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuestion(input);
          }}
          className="mx-auto flex max-w-3xl items-center gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={isStreaming}
            placeholder="Digite sua pergunta sobre os documentos..."
            className="flex-1 rounded-xl border border-zinc-300 bg-zinc-50 px-4 py-3 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-emerald-500 focus:bg-white focus:outline-none disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={isStreaming || !input.trim()}
            className="inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-zinc-900 px-4 text-sm font-medium text-white transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isStreaming ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <SendHorizontal className="h-4 w-4" />
            )}
            <span className="hidden sm:inline">Enviar</span>
          </button>
        </form>
      </div>
    </main>
  );
}

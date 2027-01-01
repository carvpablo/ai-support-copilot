export const API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ||
  "https://ai-support-copilot-zdk5.onrender.com";

export interface DocumentItem {
  doc_id: string;
  title: string | null;
  source_file: string | null;
  chunks_count: number;
  updated_at: string | null;
}

export interface Citation {
  doc_id: string;
  page_number: number;
}

export interface AgentFinalPayload {
  answer: string;
  citations: Citation[];
  found_in_docs: boolean;
  retrieved_context?: string;
  trace_id?: string;
}

export interface SseErrorPayload {
  status_code?: number;
  detail: string;
}

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${API_URL}/health`, { cache: "no-store" });
    return res.ok;
  } catch {
    return false;
  }
}

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const res = await fetch(`${API_URL}/documents`, { cache: "no-store" });
  if (!res.ok) {
    throw new Error("Não foi possível carregar os documentos.");
  }
  const data = (await res.json()) as { documents: DocumentItem[] };
  return data.documents ?? [];
}

export async function uploadDocument(
  file: File
): Promise<{ doc_id: string; chunks_saved: number }> {
  const formData = new FormData();
  formData.append("document", file);

  const res = await fetch(`${API_URL}/ingest`, {
    method: "POST",
    body: formData,
  });

  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || `Erro ao enviar arquivo (HTTP ${res.status}).`);
  }

  return body as { doc_id: string; chunks_saved: number };
}

export async function deleteDocument(docId: string): Promise<void> {
  const res = await fetch(`${API_URL}/documents/${encodeURIComponent(docId)}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || "Não foi possível remover o documento.");
  }
}

export interface StreamCallbacks {
  onStatus: (message: string) => void;
  onFinal: (payload: AgentFinalPayload) => void;
  onError: (message: string) => void;
}

export async function streamChatQuestion(
  question: string,
  callbacks: StreamCallbacks
): Promise<void> {
  const res = await fetch(`${API_URL}/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({ question }),
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    callbacks.onError(body.detail || `Erro na requisição (HTTP ${res.status}).`);
    return;
  }

  if (!res.body) {
    callbacks.onError("O servidor não retornou um stream de resposta.");
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const processEventBlock = (rawBlock: string) => {
    const lines = rawBlock.split(/\r?\n/);
    let eventType = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;

    const rawData = dataLines.join("\n");
    let parsed: unknown = rawData;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      // mantém texto puro se não for JSON
    }

    if (eventType === "status") {
      callbacks.onStatus(typeof parsed === "string" ? parsed : String(parsed));
    } else if (eventType === "final" && parsed && typeof parsed === "object") {
      callbacks.onFinal(parsed as AgentFinalPayload);
    } else if (eventType === "error") {
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        callbacks.onError((parsed as SseErrorPayload).detail);
      } else {
        callbacks.onError(typeof parsed === "string" ? parsed : "Erro ao gerar resposta.");
      }
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      if (block.trim()) {
        processEventBlock(block);
      }
    }
  }

  if (buffer.trim()) {
    processEventBlock(buffer);
  }
}

"use client";

import { useRef, useState } from "react";
import {
  FileText,
  Loader2,
  RefreshCw,
  Trash2,
  UploadCloud,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import {
  deleteDocument,
  type DocumentItem,
  uploadDocument,
} from "@/lib/api";

interface DocumentSidebarProps {
  documents: DocumentItem[];
  loadingDocs: boolean;
  apiOnline: boolean | null;
  onRefresh: () => Promise<void>;
}

export function DocumentSidebar({
  documents,
  loadingDocs,
  apiOnline,
  onRefresh,
}: DocumentSidebarProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;

    setUploading(true);
    setFeedback(null);

    let totalChunks = 0;
    let uploadedCount = 0;

    try {
      for (const file of Array.from(files)) {
        const ext = file.name.split(".").pop()?.toLowerCase();
        if (ext !== "pdf" && ext !== "md") {
          throw new Error(`"${file.name}" não é suportado. Envie apenas .pdf ou .md.`);
        }
        const res = await uploadDocument(file);
        totalChunks += res.chunks_saved;
        uploadedCount += 1;
      }

      setFeedback({
        type: "success",
        text:
          uploadedCount === 1
            ? `Documento indexado (${totalChunks} chunks).`
            : `${uploadedCount} documentos indexados (${totalChunks} chunks).`,
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Erro ao enviar documento.",
      });
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const handleDelete = async (docId: string) => {
    setDeletingId(docId);
    setFeedback(null);
    try {
      await deleteDocument(docId);
      await onRefresh();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "Erro ao remover documento.",
      });
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <aside className="flex w-full flex-col border-b border-zinc-200 bg-white lg:h-screen lg:w-88 lg:shrink-0 lg:border-r lg:border-b-0">
      <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4">
        <div>
          <h1 className="text-base font-semibold tracking-tight text-zinc-900">
            AI Support Copilot
          </h1>
          <p className="text-xs text-zinc-500">Base de conhecimento</p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
            apiOnline === true
              ? "bg-emerald-50 text-emerald-700"
              : apiOnline === false
                ? "bg-red-50 text-red-700"
                : "bg-zinc-100 text-zinc-500"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              apiOnline === true
                ? "bg-emerald-500"
                : apiOnline === false
                  ? "bg-red-500"
                  : "bg-zinc-400"
            }`}
          />
          {apiOnline === true
            ? "Online"
            : apiOnline === false
              ? "Offline"
              : "..."}
        </span>
      </div>

      {/* Dropzone */}
      <div className="p-4">
        <div
          role="button"
          tabIndex={0}
          onClick={() => !uploading && inputRef.current?.click()}
          onKeyDown={(e) => {
            if ((e.key === "Enter" || e.key === " ") && !uploading) {
              inputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            void handleFiles(e.dataTransfer.files);
          }}
          className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors ${
            isDragging
              ? "border-emerald-500 bg-emerald-50/70"
              : "border-zinc-300 bg-zinc-50/70 hover:border-zinc-400 hover:bg-zinc-100/70"
          } ${uploading ? "pointer-events-none opacity-70" : ""}`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.md,application/pdf,text/markdown"
            multiple
            className="hidden"
            onChange={(e) => void handleFiles(e.target.files)}
          />

          {uploading ? (
            <>
              <Loader2 className="mb-2 h-7 w-7 animate-spin text-emerald-600" />
              <p className="text-sm font-medium text-zinc-700">
                Processando e gerando embeddings...
              </p>
            </>
          ) : (
            <>
              <UploadCloud className="mb-2 h-7 w-7 text-zinc-400" />
              <p className="text-sm font-medium text-zinc-700">
                Arraste PDFs ou Markdown aqui
              </p>
              <p className="mt-1 text-xs text-zinc-500">
                ou clique para selecionar (máx. 10 MB)
              </p>
            </>
          )}
        </div>

        {feedback && (
          <div
            className={`mt-3 flex items-start gap-2 rounded-lg px-3 py-2 text-xs ${
              feedback.type === "success"
                ? "bg-emerald-50 text-emerald-800"
                : "bg-red-50 text-red-700"
            }`}
          >
            {feedback.type === "success" ? (
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            ) : (
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            )}
            <span>{feedback.text}</span>
          </div>
        )}
      </div>

      {/* Lista de documentos */}
      <div className="flex items-center justify-between px-5 pb-2">
        <h2 className="text-xs font-semibold tracking-wider text-zinc-500 uppercase">
          Documentos enviados ({documents.length})
        </h2>
        <button
          type="button"
          onClick={() => void onRefresh()}
          disabled={loadingDocs}
          title="Atualizar lista"
          className="rounded-md p-1 text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-700 disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loadingDocs ? "animate-spin" : ""}`}
          />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 pb-4">
        {loadingDocs && documents.length === 0 ? (
          <div className="flex items-center justify-center py-8 text-xs text-zinc-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            Carregando documentos...
          </div>
        ) : documents.length === 0 ? (
          <div className="rounded-lg border border-zinc-200/80 bg-zinc-50 px-4 py-6 text-center text-xs text-zinc-500">
            Nenhum documento indexado ainda. Arraste um PDF acima para começar.
          </div>
        ) : (
          <ul className="space-y-2">
            {documents.map((doc) => (
              <li
                key={doc.doc_id}
                className="group flex items-start justify-between gap-2 rounded-lg border border-zinc-200 bg-white p-3 transition-colors hover:border-zinc-300"
              >
                <div className="flex min-w-0 items-start gap-2.5">
                  <FileText className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  <div className="min-w-0">
                    <p
                      className="truncate text-sm font-medium text-zinc-800"
                      title={doc.source_file || doc.doc_id}
                    >
                      {doc.source_file || doc.doc_id}
                    </p>
                    <p className="mt-0.5 text-xs text-zinc-500">
                      {doc.chunks_count}{" "}
                      {doc.chunks_count === 1 ? "chunk" : "chunks"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDelete(doc.doc_id)}
                  disabled={deletingId === doc.doc_id}
                  title="Remover documento"
                  className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                >
                  {deletingId === doc.doc_id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Trash2 className="h-3.5 w-3.5" />
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </aside>
  );
}

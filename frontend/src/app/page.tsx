"use client";

import { useCallback, useEffect, useState } from "react";
import { ChatPanel } from "@/components/ChatPanel";
import { DocumentSidebar } from "@/components/DocumentSidebar";
import { checkHealth, type DocumentItem, fetchDocuments } from "@/lib/api";

export default function HomePage() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);

  const loadData = useCallback(async () => {
    setLoadingDocs(true);
    const healthy = await checkHealth();
    setApiOnline(healthy);

    if (healthy) {
      try {
        const docs = await fetchDocuments();
        setDocuments(docs);
      } catch {
        setDocuments([]);
      }
    }
    setLoadingDocs(false);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <DocumentSidebar
        documents={documents}
        loadingDocs={loadingDocs}
        apiOnline={apiOnline}
        onRefresh={loadData}
      />
      <ChatPanel />
    </div>
  );
}

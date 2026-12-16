import { Navigate, Route, Routes } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { AppShell } from "@/components/Layout";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useAuth } from "@/context/AuthContext";
import { SessionsProvider } from "@/context/SessionsContext";
import { ChatPage } from "@/pages/ChatPage";
import { EditSummaryPage } from "@/pages/EditSummaryPage";
import { MyUploadsPage } from "@/pages/MyUploadsPage";
import { LoginPage } from "@/pages/LoginPage";
import { SummariesPage } from "@/pages/SummariesPage";
import { KnowledgeDetailPage } from "@/pages/KnowledgeDetailPage";
import { PromptsPage } from "@/pages/PromptsPage";
import { SkillsPage } from "@/pages/SkillsPage";
import { McpPage } from "@/pages/McpPage";
import { KnowledgePage } from "@/pages/KnowledgePage";
import { VectorDbDetailPage } from "@/pages/VectorDbDetailPage";
import { VectorDbPage } from "@/pages/VectorDbPage";

export function App() {
  const { authenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center text-muted-foreground">
        <Loader2 className="mr-2 size-5 animate-spin" />
        Lade…
      </div>
    );
  }

  if (!authenticated) {
    return (
      <>
        <LoginPage />
        <Toaster />
      </>
    );
  }

  return (
    <TooltipProvider>
      <SessionsProvider>
      <AppShell>
        <div className="h-full overflow-y-auto">
          <Routes>
            <Route path="/" element={<ChatPage />} />
            <Route path="/c/:sessionId" element={<ChatPage />} />
            <Route path="/login" element={<Navigate to="/" replace />} />
            <Route path="/admin/*" element={<Navigate to="/" replace />} />
            <Route path="/uploads" element={<MyUploadsPage />} />
            <Route path="/knowledge" element={<KnowledgePage />} />
            <Route path="/prompts" element={<PromptsPage />} />
            <Route path="/skills" element={<SkillsPage />} />
            <Route path="/mcp" element={<McpPage />} />
            <Route path="/knowledge/:id" element={<KnowledgeDetailPage />} />
            <Route path="/documents" element={<Navigate to="/knowledge" replace />} />
            <Route
              path="/documents/upload"
              element={<Navigate to="/knowledge" replace />}
            />
            <Route path="/vectordb" element={<VectorDbPage />} />
            <Route path="/vectordb/:docId" element={<VectorDbDetailPage />} />
            <Route path="/summaries" element={<SummariesPage />} />
            <Route path="/summaries/:filename" element={<EditSummaryPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </AppShell>
      </SessionsProvider>
      <Toaster />
    </TooltipProvider>
  );
}

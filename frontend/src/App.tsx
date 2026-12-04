import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { api } from "./api/client";
import { Layout, type NavTab } from "./components/Layout";
import { AlertsPage } from "./pages/AlertsPage";
import { ImportCompsPage } from "./pages/ImportCompsPage";
import { SearchPage } from "./pages/SearchPage";
import { SettingsPage } from "./pages/SettingsPage";
import { WatchlistPage } from "./pages/WatchlistPage";
import type { HealthResponse } from "./types/api";

interface ToastState {
  id: number;
  message: string;
  kind: "success" | "error";
}

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("search");
  const [searchQuery, setSearchQuery] = useState<string | undefined>(undefined);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [darkMode, setDarkMode] = useState(true);
  const [toast, setToast] = useState<ToastState | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [darkMode]);

  const refreshHealth = useCallback(async () => {
    try {
      const data = await api.getHealth();
      setHealth(data);
    } catch {
      // backend may be starting
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  const showToast = useCallback((message: string, kind: "success" | "error" = "success") => {
    const id = Date.now();
    setToast({ id, message, kind });
    window.setTimeout(() => {
      setToast((current) => (current?.id === id ? null : current));
    }, 4000);
  }, []);

  const handleCheckFromWatch = (query: string) => {
    setSearchQuery(query);
    setActiveTab("search");
  };

  const defaultZip = health?.zip_code ?? "42001";
  const defaultRadius = health?.radius_miles ?? 20;

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      health={health}
      darkMode={darkMode}
      onToggleDarkMode={() => setDarkMode((v) => !v)}
    >
      {activeTab === "search" && (
        <SearchPage
          initialQuery={searchQuery}
          defaultZip={defaultZip}
          defaultRadius={defaultRadius}
          onWatchCreated={() => void refreshHealth()}
          onToast={showToast}
        />
      )}

      {activeTab === "watchlist" && (
        <WatchlistPage
          defaultZip={defaultZip}
          defaultRadius={defaultRadius}
          onCheckQuery={handleCheckFromWatch}
          onChanged={() => void refreshHealth()}
          onToast={showToast}
        />
      )}

      {activeTab === "alerts" && (
        <AlertsPage onUpdated={() => void refreshHealth()} onToast={showToast} />
      )}

      {activeTab === "import" && <ImportCompsPage onToast={showToast} />}

      {activeTab === "settings" && (
        <SettingsPage onSaved={() => void refreshHealth()} onToast={showToast} />
      )}

      {toast && (
        <div
          role="status"
          className={`fixed right-5 bottom-5 z-50 flex items-center gap-2 rounded-xl border px-4 py-3 text-xs font-medium shadow-xl backdrop-blur ${
            toast.kind === "error"
              ? "border-rose-500/40 bg-rose-950/90 text-rose-100"
              : "border-emerald-500/40 bg-slate-900/95 text-emerald-200"
          }`}
        >
          {toast.kind === "error" ? (
            <XCircle className="h-4 w-4 text-rose-400" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          )}
          <span>{toast.message}</span>
        </div>
      )}
    </Layout>
  );
}

export default App;

import { useState, type ReactNode } from "react";
import {
  Bell,
  Bookmark,
  Database,
  MapPin,
  Menu,
  Moon,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Upload,
  X,
} from "lucide-react";
import type { HealthResponse } from "../types/api";

export type NavTab = "search" | "watchlist" | "alerts" | "import" | "settings";

interface LayoutProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  health: HealthResponse | null;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  children: ReactNode;
}

export function Layout({
  activeTab,
  onSelectTab,
  health,
  darkMode,
  onToggleDarkMode,
  children,
}: LayoutProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const navItems: {
    id: NavTab;
    label: string;
    icon: typeof Search;
    badge?: number;
  }[] = [
    { id: "search", label: "Deal Check", icon: Search },
    {
      id: "watchlist",
      label: "Watchlist",
      icon: Bookmark,
      badge: health?.active_watches,
    },
    {
      id: "alerts",
      label: "Alerts Feed",
      icon: Bell,
      badge: health?.total_alerts,
    },
    { id: "import", label: "Import Comps", icon: Upload },
    { id: "settings", label: "Settings", icon: Settings },
  ];

  const handleNav = (id: NavTab) => {
    onSelectTab(id);
    setMobileMenuOpen(false);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-[#090d16] dark:text-slate-100">
      {/* Mobile Header */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur dark:border-slate-800/80 dark:bg-[#0c1220]/90 lg:hidden">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setMobileMenuOpen((v) => !v)}
            className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            aria-label="Toggle navigation menu"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
          <span className="text-sm font-semibold tracking-tight">eBay Deal Finder</span>
        </div>
        <div className="flex items-center gap-2">
          {health?.mock_mode && (
            <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
              Mock Mode
            </span>
          )}
          <button
            type="button"
            onClick={onToggleDarkMode}
            className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-800"
            aria-label="Toggle color theme"
          >
            {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </header>

      <div className="mx-auto flex max-w-[1440px]">
        {/* Sidebar */}
        <aside
          className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 dark:border-slate-800/80 dark:bg-[#0c1220] lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 ${
            mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-slate-800/80">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-emerald-500 to-teal-600 font-mono text-sm font-bold text-white shadow-sm shadow-emerald-500/20">
                DF
              </div>
              <div>
                <div className="text-sm font-semibold tracking-tight">eBay Deal Finder</div>
                <div className="text-[11px] text-slate-500 dark:text-slate-400">
                  Local Pricing Dashboard
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              className="rounded p-1 text-slate-400 hover:text-slate-600 lg:hidden"
              aria-label="Close navigation"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <nav className="flex-1 space-y-1 p-3" aria-label="Primary navigation">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNav(item.id)}
                  className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-emerald-500/12 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/60 dark:hover:text-slate-100"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span
                      className={`rounded-full px-2 py-0.5 font-mono text-[11px] ${
                        isActive
                          ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-200"
                          : "bg-slate-200/80 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* Status Footer */}
          <div className="space-y-2.5 border-t border-slate-200 p-4 dark:border-slate-800/80">
            <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/8 px-3 py-2 text-xs text-emerald-800 dark:text-emerald-300">
              <div className="flex items-center gap-1.5 font-medium">
                <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                Alert-Only Mode
              </div>
              <p className="mt-0.5 text-[11px] text-emerald-700/80 dark:text-emerald-300/75">
                Never auto-bids or buys. Links directly to eBay.
              </p>
            </div>

            {health && (
              <div className="space-y-1.5 text-xs text-slate-500 dark:text-slate-400">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5" />
                    Location
                  </span>
                  <span className="font-mono text-slate-700 dark:text-slate-200">
                    {health.zip_code} · {health.radius_miles} mi
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <Database className="h-3.5 w-3.5" />
                    Source
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[11px] ${
                      health.mock_mode
                        ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                        : "bg-sky-500/15 text-sky-700 dark:text-sky-300"
                    }`}
                  >
                    {health.mock_mode ? "Mock Fixtures" : "Live eBay API"}
                  </span>
                </div>
              </div>
            )}

            <button
              type="button"
              onClick={onToggleDarkMode}
              className="hidden w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-800/70 lg:flex"
            >
              <span>{darkMode ? "Dark Mode" : "Light Mode"}</span>
              {darkMode ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
          </div>
        </aside>

        {/* Backdrop for mobile drawer */}
        {mobileMenuOpen && (
          <div
            className="fixed inset-0 z-30 bg-slate-950/60 backdrop-blur-xs lg:hidden"
            onClick={() => setMobileMenuOpen(false)}
          />
        )}

        {/* Main Content */}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}

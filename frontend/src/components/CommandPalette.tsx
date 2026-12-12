"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Command } from "cmdk";
import {
  Search,
  History,
  Layers,
  GitCompare,
  Cpu,
  ArrowRight,
  Clock,
  Sparkles,
  Briefcase,
  ShieldCheck,
  ShieldOff,
  Radar,
  Bell,
  Key,
  Plug,
} from "lucide-react";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import { apiFetch } from "@/lib/api";

interface QuickSearchItem {
  id: string;
  target: string;
  status: string;
  created_at?: string;
}

export default function CommandPalette() {
  const { commandOpen, setCommandOpen, toggleCommandOpen } = useWorkspaceStore();
  const [recent, setRecent] = useState<QuickSearchItem[]>([]);
  const [inputValue, setInputValue] = useState("");
  const router = useRouter();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        toggleCommandOpen();
      } else if (e.key === "Escape" && commandOpen) {
        setCommandOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [commandOpen, setCommandOpen, toggleCommandOpen]);

  useEffect(() => {
    if (!commandOpen) return;
    let active = true;
    (async () => {
      try {
        const res = await apiFetch("/api/v1/search/quick-index?limit=15");
        if (!res.ok) return;
        const json = await res.json();
        if (active && json?.items) {
          setRecent(json.items);
        }
      } catch {
        // ignore quick-index errors
      }
    })();
    return () => {
      active = false;
    };
  }, [commandOpen]);

  const navigate = (href: string) => {
    setCommandOpen(false);
    setInputValue("");
    router.push(href);
  };

  const launchInstantSearch = async () => {
    const q = inputValue.trim();
    if (!q) return;
    setCommandOpen(false);
    setInputValue("");
    try {
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify({ query: q }),
      });
      const json = await res.json();
      if (res.ok && json.search_id) {
        router.push(`/dashboard/${json.search_id}`);
      }
    } catch {
      router.push("/");
    }
  };

  if (!commandOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[14vh] bg-black/65 backdrop-blur-sm px-4"
      onClick={() => setCommandOpen(false)}
    >
      <div
        className="w-full max-w-xl rounded-2xl border border-white/15 bg-slate-950/95 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <Command className="w-full text-slate-100" shouldFilter={true}>
          <div className="flex items-center border-b border-white/10 px-4">
            <Search className="w-4 h-4 text-muted-foreground mr-2.5 shrink-0" />
            <Command.Input
              autoFocus
              value={inputValue}
              onValueChange={setInputValue}
              placeholder="Jump to a scan, navigate, or type an email/username to investigate..."
              className="w-full h-12 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            />
            <kbd className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-white/10 text-muted-foreground">
              ESC
            </kbd>
          </div>

          <Command.List className="max-h-80 overflow-y-auto p-2 space-y-1">
            <Command.Empty className="py-6 text-center text-xs text-muted-foreground">
              No matching commands or recent scans.
            </Command.Empty>

            {inputValue.trim().length >= 2 && (
              <Command.Group heading="Quick Action" className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-2 py-1">
                <Command.Item
                  value={`investigate ${inputValue}`}
                  onSelect={launchInstantSearch}
                  className="flex items-center justify-between px-3 py-2.5 rounded-lg text-sm cursor-pointer aria-selected:bg-indigo-500/20 aria-selected:text-indigo-200"
                >
                  <span className="flex items-center gap-2.5">
                    <Sparkles className="w-4 h-4 text-indigo-400" />
                    <span>
                      Investigate <strong className="text-white">{inputValue.trim()}</strong>
                    </span>
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-muted-foreground" />
                </Command.Item>
              </Command.Group>
            )}

            <Command.Group heading="Navigation" className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-2 py-1">
              <Command.Item
                value="New Investigation Home"
                onSelect={() => navigate("/")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Search className="w-4 h-4 text-indigo-400" />
                <span>New Investigation</span>
              </Command.Item>
              <Command.Item
                value="Investigation Cases Workspaces"
                onSelect={() => navigate("/cases")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Briefcase className="w-4 h-4 text-indigo-400" />
                <span>Investigation Cases</span>
              </Command.Item>
              <Command.Item
                value="Search History"
                onSelect={() => navigate("/history")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <History className="w-4 h-4 text-sky-400" />
                <span>Search History</span>
              </Command.Item>
              <Command.Item
                value="Bulk CSV Scan"
                onSelect={() => navigate("/bulk")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Layers className="w-4 h-4 text-emerald-400" />
                <span>Bulk CSV Scan</span>
              </Command.Item>
              <Command.Item
                value="Compare Scans Diff"
                onSelect={() => navigate("/diff")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <GitCompare className="w-4 h-4 text-amber-400" />
                <span>Side-by-Side Scan Diff</span>
              </Command.Item>
              <Command.Item
                value="Background Jobs Queue"
                onSelect={() => navigate("/jobs")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Cpu className="w-4 h-4 text-purple-400" />
                <span>Background Jobs Queue</span>
              </Command.Item>
              <Command.Item
                value="Protect My Footprint Self Audit"
                onSelect={() => navigate("/protect")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                <span>Protect My Footprint (Self-Audit)</span>
              </Command.Item>
              <Command.Item
                value="Public Opt-Out Privacy Portal"
                onSelect={() => navigate("/opt-out")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <ShieldOff className="w-4 h-4 text-amber-400" />
                <span>Public Opt-Out Portal</span>
              </Command.Item>
              <Command.Item
                value="Watchlists Monitoring"
                onSelect={() => navigate("/watchlists")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Radar className="w-4 h-4 text-indigo-400" />
                <span>Watchlists & Monitoring</span>
              </Command.Item>
              <Command.Item
                value="Alert Channels Settings"
                onSelect={() => navigate("/settings/alerts")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Bell className="w-4 h-4 text-sky-400" />
                <span>Alert Channels & Logs</span>
              </Command.Item>
              <Command.Item
                value="Developer API Keys"
                onSelect={() => navigate("/settings/developer")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Key className="w-4 h-4 text-emerald-400" />
                <span>Developer API Keys</span>
              </Command.Item>
              <Command.Item
                value="BYOK Provider Integrations"
                onSelect={() => navigate("/settings/integrations")}
                className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
              >
                <Plug className="w-4 h-4 text-purple-400" />
                <span>BYOK Provider Integrations</span>
              </Command.Item>
            </Command.Group>

            {recent.length > 0 && (
              <Command.Group heading="Recent Scans" className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-2 py-1">
                {recent.map((item) => (
                  <Command.Item
                    key={item.id}
                    value={`${item.target} ${item.id}`}
                    onSelect={() => navigate(`/dashboard/${item.id}`)}
                    className="flex items-center justify-between px-3 py-2 rounded-lg text-sm cursor-pointer aria-selected:bg-white/10"
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <Clock className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                      <span className="truncate font-mono text-xs">{item.target}</span>
                    </span>
                    <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-white/5 text-muted-foreground">
                      {item.status}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}
          </Command.List>
        </Command>
      </div>
    </div>
  );
}

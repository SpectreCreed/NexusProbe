"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { CaseSummary } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { X, FolderPlus, Search, Check } from "lucide-react";
import { toast } from "sonner";

export default function AttachSearchModal({
  open,
  mode,
  caseId,
  searchId,
  onClose,
  onAttached,
}: {
  open: boolean;
  mode: "attach-search-to-case" | "add-search-to-existing-case";
  caseId?: string;
  searchId?: string;
  onClose: () => void;
  onAttached?: () => void;
}) {
  const [items, setItems] = useState<any[]>([]);
  const [filter, setFilter] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    (async () => {
      try {
        if (mode === "attach-search-to-case") {
          const res = await apiFetch("/api/v1/history?limit=50");
          const json = await res.json();
          if (active) setItems(json.searches || []);
        } else {
          const res = await apiFetch("/api/v1/cases");
          const json = await res.json();
          if (active) setItems(json.cases || []);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [open, mode]);

  if (!open) return null;

  const handleAttach = async (targetId: string) => {
    const cid = mode === "attach-search-to-case" ? caseId : targetId;
    const sid = mode === "attach-search-to-case" ? targetId : searchId;
    if (!cid || !sid) return;
    try {
      const res = await apiFetch(`/api/v1/cases/${cid}/searches`, {
        method: "POST",
        body: JSON.stringify({ search_id: sid }),
      });
      if (!res.ok) throw new Error("Attach failed");
      toast.success("Search linked to case.");
      onAttached?.();
      onClose();
    } catch {
      toast.error("Could not link search to case.");
    }
  };

  const filtered = items.filter((it) => {
    const q = filter.trim().toLowerCase();
    if (!q) return true;
    const text = mode === "attach-search-to-case"
      ? `${it.email || it.target || ""} ${it.id}`
      : `${(it as CaseSummary).title} ${(it as CaseSummary).description}`;
    return text.toLowerCase().includes(q);
  });

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-2xl border border-white/15 bg-slate-950 p-5 space-y-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold flex items-center gap-2">
            <FolderPlus className="w-4 h-4 text-indigo-400" />
            {mode === "attach-search-to-case" ? "Attach Search to Case" : "Add Scan to Case"}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={
              mode === "attach-search-to-case"
                ? "Filter recent searches..."
                : "Filter cases..."
            }
            className="pl-8 h-9 text-xs bg-white/[0.03] border-white/10"
          />
        </div>

        <div className="max-h-72 overflow-y-auto space-y-2">
          {loading ? (
            <p className="text-xs text-muted-foreground text-center py-6">Loading...</p>
          ) : filtered.length === 0 ? (
            <p className="text-xs text-muted-foreground text-center py-6">No matching items.</p>
          ) : (
            filtered.map((it) => (
              <div
                key={it.id}
                className="flex items-center justify-between gap-2 p-2.5 rounded-lg border border-white/10 bg-white/[0.02]"
              >
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-slate-100 truncate">
                    {mode === "attach-search-to-case" ? it.email || it.target : it.title}
                  </p>
                  <p className="text-[10px] font-mono text-muted-foreground truncate">
                    #{it.id.slice(0, 8)} · {it.status}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => handleAttach(it.id)}
                  className="h-7 text-xs shrink-0"
                >
                  <Check className="w-3 h-3 mr-1" />
                  Select
                </Button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

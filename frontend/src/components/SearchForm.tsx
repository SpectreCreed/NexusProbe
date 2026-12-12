"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Search, Mail, AtSign, User, Phone, Globe } from "lucide-react";
import { Loader } from "@/components/motion/loader";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { apiFetch } from "@/lib/api";

type TargetType = "email" | "username" | "name" | "phone" | "domain";

const TARGET_TABS: {
  id: TargetType;
  label: string;
  placeholder: string;
  icon: typeof Mail;
}[] = [
  { id: "email", label: "Email", placeholder: "target@example.com", icon: Mail },
  { id: "username", label: "Username", placeholder: "torvalds or @torvalds", icon: AtSign },
  { id: "name", label: "Full Name", placeholder: "Jane Doe", icon: User },
  { id: "phone", label: "Phone", placeholder: "+1 415 555 0199", icon: Phone },
  { id: "domain", label: "Domain", placeholder: "example.com", icon: Globe },
];

const EMAIL_RE = /^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$/;

export default function SearchForm() {
  const [targetType, setTargetType] = useState<TargetType>("email");
  const [query, setQuery] = useState("");
  const [forceRefresh, setForceRefresh] = useState(false);
  const [loading, setLoading] = useState(false);
  const router = useRouter();

  const activeTab = TARGET_TABS.find((t) => t.id === targetType) ?? TARGET_TABS[0];

  const handleQueryChange = (val: string) => {
    setQuery(val);
    if (targetType !== "email" && EMAIL_RE.test(val.trim())) {
      setTargetType("email");
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;

    if (targetType === "email" && !EMAIL_RE.test(trimmed)) {
      toast.error("Please enter a valid email address.");
      return;
    }
    if (targetType === "domain" && (!trimmed.includes(".") || trimmed.includes(" "))) {
      toast.error("Please enter a valid domain (e.g. example.com).");
      return;
    }
    if (targetType !== "email" && trimmed.replace(/^@/, "").length < 2) {
      toast.error("Please enter at least 2 characters.");
      return;
    }

    setLoading(true);
    try {
      const payload = {
        query: trimmed,
        target_type: targetType,
        force_refresh: forceRefresh,
        ...(targetType === "email" ? { email: trimmed.toLowerCase() } : {}),
      };
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        throw new Error(data.error || data.detail || "Failed to start search");
      }

      router.push(`/dashboard/${data.search_id}`);
    } catch (error: any) {
      toast.error(error.message);
      setLoading(false);
    }
  };

  return (
    <div className="w-full max-w-2xl mx-auto z-10 relative space-y-3">
      <div className="flex flex-wrap items-center justify-center gap-2">
        {TARGET_TABS.map((tab) => {
          const Icon = tab.icon;
          const active = targetType === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setTargetType(tab.id)}
              className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition-all border ${
                active
                  ? "bg-indigo-500/20 text-indigo-300 border-indigo-500/40 shadow-sm"
                  : "bg-white/[0.03] text-muted-foreground border-white/10 hover:text-foreground hover:bg-white/[0.06]"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-3 w-full">
        <div className="flex-1 relative">
          <div className="absolute left-4 top-1/2 -translate-y-1/2 text-muted-foreground">
            <Search className="w-5 h-5" />
          </div>
          <Input
            type={targetType === "email" ? "email" : "text"}
            name="query"
            value={query}
            onChange={(e) => handleQueryChange(e.target.value)}
            placeholder={activeTab.placeholder}
            className="pl-12 h-12 text-base bg-background/50 border-input shadow-sm"
            required
            autoComplete="off"
            spellCheck="false"
          />
        </div>
        <Button
          type="submit"
          disabled={!query.trim() || loading}
          className="h-12 px-8 min-w-36 text-base"
        >
          {loading ? (
            <Loader variant="scramble" size={24} labels={{ scramble: "WAIT" }} />
          ) : (
            "Investigate"
          )}
        </Button>
      </form>

      <div className="flex items-center justify-center gap-4 text-xs text-muted-foreground">
        {targetType === "phone" && (
          <span>Supports E.164 (+14155550199) or local formats</span>
        )}
        <label className="inline-flex items-center gap-1.5 cursor-pointer hover:text-foreground">
          <input
            type="checkbox"
            checked={forceRefresh}
            onChange={(e) => setForceRefresh(e.target.checked)}
            className="rounded border-white/20"
          />
          Bypass Cache (Force Refresh)
        </label>
      </div>
    </div>
  );
}

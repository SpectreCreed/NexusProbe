"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import SettingsNav from "@/components/SettingsNav";
import ByokProviderCard, { type ByokProviderItem } from "@/components/ByokProviderCard";
import { Plug, ShieldCheck } from "lucide-react";

const PROVIDER_META: Record<string, { label: string; category: "OSINT" | "AI" }> = {
  github: { label: "GitHub", category: "OSINT" },
  hunter: { label: "Hunter.io", category: "OSINT" },
  apollo: { label: "Apollo.io", category: "OSINT" },
  pdl: { label: "People Data Labs", category: "OSINT" },
  serpapi: { label: "SerpAPI", category: "OSINT" },
  openai: { label: "OpenAI", category: "AI" },
  anthropic: { label: "Anthropic", category: "AI" },
  openrouter: { label: "OpenRouter", category: "AI" },
};

export default function IntegrationsSettingsPage() {
  const [providers, setProviders] = useState<ByokProviderItem[]>([]);

  const load = async () => {
    try {
      const res = await apiFetch("/api/v1/settings/byok");
      if (!res.ok) return;
      setProviders((await res.json()).providers || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    load();
  }, []);

  const osintProviders = providers.filter((p) => PROVIDER_META[p.provider]?.category === "OSINT");
  const aiProviders = providers.filter((p) => PROVIDER_META[p.provider]?.category === "AI");

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <Plug className="w-6 h-6 text-indigo-400" />
          BYOK Provider Integrations
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Bring Your Own Key for OSINT enrichment and AI models. Keys are encrypted at rest with AES-256-GCM.
        </p>
      </div>

      <SettingsNav />

      <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-3.5 flex items-center gap-2.5 text-xs text-emerald-200">
        <ShieldCheck className="w-4 h-4 shrink-0 text-emerald-400" />
        <span>
          Keys are encrypted per-user with AES-256-GCM + AAD binding and never returned in plaintext after saving.
        </span>
      </div>

      <div className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          OSINT & Enrichment Providers
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {osintProviders.map((p) => (
            <ByokProviderCard
              key={p.provider}
              item={p}
              label={PROVIDER_META[p.provider]?.label || p.provider}
              category="OSINT"
              onUpdated={load}
            />
          ))}
        </div>
      </div>

      <div className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          AI Model Providers
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {aiProviders.map((p) => (
            <ByokProviderCard
              key={p.provider}
              item={p}
              label={PROVIDER_META[p.provider]?.label || p.provider}
              category="AI"
              onUpdated={load}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

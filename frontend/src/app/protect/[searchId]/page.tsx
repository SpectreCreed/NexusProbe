"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import type { RemediationSummary } from "@/types/phaseC";
import RemediationChecklist from "@/components/protect/RemediationChecklist";
import { ArrowLeft } from "lucide-react";

export default function ProtectSearchPage({
  params,
}: {
  params: Promise<{ searchId: string }>;
}) {
  const { searchId } = use(params);
  const [summary, setSummary] = useState<RemediationSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await apiFetch(`/api/v1/self-audit/${searchId}`);
        if (!res.ok) return;
        const json = await res.json();
        if (active && json.summary) setSummary(json.summary);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [searchId]);

  return (
    <div className="max-w-4xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex items-center justify-between">
        <Link
          href={`/dashboard/${searchId}`}
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to OSINT Dashboard
        </Link>
      </div>

      {loading ? (
        <p className="text-sm text-muted-foreground">Evaluating remediation rules...</p>
      ) : summary ? (
        <RemediationChecklist initialSummary={summary} />
      ) : (
        <p className="text-sm text-red-400">Could not load self-audit for this scan.</p>
      )}
    </div>
  );
}

"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import type { RedactionMode, TlpLevel } from "@/types/phaseC";
import BrandingSettingsForm from "@/components/reports/BrandingSettingsForm";
import { Button } from "@/components/ui/button";
import { FileText, Download, X } from "lucide-react";
import { toast } from "sonner";

const ALL_SECTIONS = [
  { id: "executive_summary", label: "Executive Summary" },
  { id: "risk_breakdown", label: "Risk Breakdown" },
  { id: "breaches", label: "Data Breaches" },
  { id: "social_profiles", label: "Social & Dev Profiles" },
  { id: "domain_infrastructure", label: "Domain & DNS" },
  { id: "remediation_plan", label: "Remediation Plan" },
  { id: "case_notes", label: "Case Notes" },
];

export default function ReportBuilderModal({
  open,
  resourceType,
  resourceId,
  onClose,
}: {
  open: boolean;
  resourceType: "search" | "case";
  resourceId: string;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<"export" | "branding">("export");
  const [format, setFormat] = useState<"pdf" | "html">("pdf");
  const [tlp, setTlp] = useState<TlpLevel>("TLP:AMBER");
  const [redaction, setRedaction] = useState<RedactionMode>("none");
  const [sections, setSections] = useState<string[]>(ALL_SECTIONS.map((s) => s.id));
  const [downloading, setDownloading] = useState(false);

  if (!open) return null;

  const toggleSection = (id: string) => {
    setSections((prev) =>
      prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]
    );
  };

  const handleDownload = async () => {
    setDownloading(true);
    try {
      const res = await apiFetch("/api/v1/export/custom", {
        method: "POST",
        body: JSON.stringify({
          ...(resourceType === "search" ? { search_id: resourceId } : { case_id: resourceId }),
          format,
          tlp_level: tlp,
          redaction_mode: redaction,
          sections,
          include_remediation: sections.includes("remediation_plan"),
        }),
      });
      if (!res.ok) throw new Error("Export failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `nexusprobe-${resourceType}-${resourceId.slice(0, 8)}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success(`Custom ${format.toUpperCase()} report downloaded.`);
    } catch {
      toast.error("Could not generate custom report.");
    } finally {
      setDownloading(false);
    }
  };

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
            <FileText className="w-4 h-4 text-indigo-400" />
            Custom Branded Report Builder
          </h3>
          <button type="button" onClick={onClose}>
            <X className="w-4 h-4 text-muted-foreground" />
          </button>
        </div>

        <div className="flex gap-2 border-b border-white/10 pb-2 text-xs">
          <button
            type="button"
            onClick={() => setTab("export")}
            className={`px-3 py-1.5 rounded-lg font-semibold ${
              tab === "export" ? "bg-indigo-500/20 text-indigo-200" : "text-muted-foreground"
            }`}
          >
            Configure Export
          </button>
          <button
            type="button"
            onClick={() => setTab("branding")}
            className={`px-3 py-1.5 rounded-lg font-semibold ${
              tab === "branding" ? "bg-indigo-500/20 text-indigo-200" : "text-muted-foreground"
            }`}
          >
            Organization Branding
          </button>
        </div>

        {tab === "export" ? (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-3 gap-2">
              <div className="space-y-1">
                <label className="text-muted-foreground">Format</label>
                <select
                  value={format}
                  onChange={(e) => setFormat(e.target.value as "pdf" | "html")}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2.5"
                >
                  <option value="pdf">PDF Document</option>
                  <option value="html">Styled HTML5</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-muted-foreground">Classification</label>
                <select
                  value={tlp}
                  onChange={(e) => setTlp(e.target.value as TlpLevel)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2.5"
                >
                  <option value="TLP:CLEAR">TLP:CLEAR</option>
                  <option value="TLP:GREEN">TLP:GREEN</option>
                  <option value="TLP:AMBER">TLP:AMBER</option>
                  <option value="TLP:RED">TLP:RED</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-muted-foreground">Redaction</label>
                <select
                  value={redaction}
                  onChange={(e) => setRedaction(e.target.value as RedactionMode)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2.5"
                >
                  <option value="none">None</option>
                  <option value="partial">Partial</option>
                  <option value="strict">Strict</option>
                </select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-muted-foreground">Included Sections</label>
              <div className="grid grid-cols-2 gap-1.5">
                {ALL_SECTIONS.map((sec) => {
                  const checked = sections.includes(sec.id);
                  return (
                    <label
                      key={sec.id}
                      className="flex items-center gap-2 p-2 rounded-lg border border-white/10 bg-white/[0.02] cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSection(sec.id)}
                        className="accent-indigo-500"
                      />
                      <span>{sec.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <Button
                size="sm"
                onClick={handleDownload}
                disabled={downloading || sections.length === 0}
                className="bg-indigo-600 hover:bg-indigo-500 text-white"
              >
                <Download className="w-3.5 h-3.5 mr-1.5" />
                {downloading ? "Generating..." : `Download ${format.toUpperCase()}`}
              </Button>
            </div>
          </div>
        ) : (
          <BrandingSettingsForm onSaved={() => setTab("export")} />
        )}
      </div>
    </div>
  );
}

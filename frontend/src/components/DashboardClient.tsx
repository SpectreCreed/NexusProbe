"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { streamSearchEvents } from "@/lib/sse";
import IdentityGraph from "@/components/IdentityGraph";
import ModuleProgressMatrix from "@/components/scan/ModuleProgressMatrix";
import ResultFilterBar from "@/components/scan/ResultFilterBar";
import TimelineView from "@/components/viz/TimelineView";
import GeoInfraMap from "@/components/viz/GeoInfraMap";
import AttachSearchModal from "@/components/cases/AttachSearchModal";
import ShareLinkDialog from "@/components/share/ShareLinkDialog";
import ReportBuilderModal from "@/components/reports/ReportBuilderModal";
import AddToWatchlistButton from "@/components/AddToWatchlistButton";
import { useWorkspaceStore, ModuleProgressItem } from "@/store/useWorkspaceStore";
import { Loader } from "@/components/motion/loader";
import { toast } from "sonner";
import {
  AlertCircle, ArrowLeft, MapPin, Building2, Users,
  Star, ExternalLink, Globe, ShieldAlert, ShieldCheck, ShieldX,
  Mail, Code2, BookOpen, Calendar, Link2, AlertTriangle,
  CheckCircle2, Server, Lock, Database, ChevronRight, Eye,
  GitBranch, KeyRound, Sparkles, Search, Briefcase, GraduationCap,
  Archive, FileText, Network, Download, Printer, FileWarning,
  Phone, RefreshCw, GitCompare, Clock, FolderPlus, Share2,
} from "lucide-react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import {
  faGithub, faSpotify, faSnapchat, faReddit, faPinterest, faTumblr,
  faTwitch, faDiscord, faPaypal, faEbay, faEtsy, faWordpress, faMedium,
  faTiktok, faSlack, faTrello, faWhatsapp, faTelegram, faSkype, faAmazon,
  faApple, faGoogle, faMicrosoft, faSteam, faGitlab, faBitbucket,
  faStackOverflow, faQuora, faFlickr, faPatreon, faSoundcloud, faVimeoV,
  faDropbox, faDuolingo, faYoutube, faInstagram, faFacebook,
} from "@fortawesome/free-brands-svg-icons";

import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

// ─── Platform icon map ────────────────────────────────────────────────────────
const faBrandsMap: Record<string, any> = {
  spotify: faSpotify, snapchat: faSnapchat, reddit: faReddit, pinterest: faPinterest,
  tumblr: faTumblr, twitch: faTwitch, discord: faDiscord, paypal: faPaypal, ebay: faEbay,
  etsy: faEtsy, wordpress: faWordpress, medium: faMedium, tiktok: faTiktok, slack: faSlack,
  trello: faTrello, vimeo: faVimeoV, whatsapp: faWhatsapp, telegram: faTelegram, skype: faSkype,
  amazon: faAmazon, apple: faApple, google: faGoogle, microsoft: faMicrosoft, steam: faSteam,
  gitlab: faGitlab, bitbucket: faBitbucket, stackoverflow: faStackOverflow, quora: faQuora,
  flickr: faFlickr, patreon: faPatreon, soundcloud: faSoundcloud,
  dropbox: faDropbox, duolingo: faDuolingo,
  youtube: faYoutube, instagram: faInstagram, facebook: faFacebook,
};

const getPlatformIcon = (platform: string) => {
  if (!platform) return <Globe className="w-5 h-5" />;
  const p = platform.toLowerCase();
  if (p.includes("github")) return <FontAwesomeIcon icon={faGithub} className="w-5 h-5" />;
  for (const [key, icon] of Object.entries(faBrandsMap)) {
    if (p.includes(key)) return <FontAwesomeIcon icon={icon} className="w-5 h-5" />;
  }
  return <Globe className="w-5 h-5" />;
};

// ─── Risk gauge colours ───────────────────────────────────────────────────────
const getRiskColor = (score: number) => {
  if (score >= 75) return { stroke: "#ef4444", text: "text-red-400", bg: "bg-red-500/10", border: "border-red-500/30" };
  if (score >= 50) return { stroke: "#f97316", text: "text-orange-400", bg: "bg-orange-500/10", border: "border-orange-500/30" };
  if (score >= 25) return { stroke: "#f59e0b", text: "text-amber-400", bg: "bg-amber-500/10", border: "border-amber-500/30" };
  return { stroke: "#10b981", text: "text-emerald-400", bg: "bg-emerald-500/10", border: "border-emerald-500/30" };
};

// ─── Circular Risk Gauge ──────────────────────────────────────────────────────
function RiskGauge({ score, label }: { score: number; label: string }) {
  const colors = getRiskColor(score);
  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (score / 100) * circumference;

  return (
    <div className="flex flex-col items-center gap-2">
      <div className="relative w-36 h-36">
        <svg className="w-full h-full -rotate-90" viewBox="0 0 120 120">
          <circle cx="60" cy="60" r={radius} fill="none" stroke="currentColor"
            strokeWidth="10" className="text-white/5" />
          <circle cx="60" cy="60" r={radius} fill="none" stroke={colors.stroke}
            strokeWidth="10" strokeLinecap="round"
            strokeDasharray={circumference} strokeDashoffset={dashOffset}
            style={{ transition: "stroke-dashoffset 1s ease" }} />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className={`text-3xl font-black ${colors.text}`}>{score}</span>
          <span className="text-[10px] text-muted-foreground uppercase tracking-widest">/ 100</span>
        </div>
      </div>
      <Badge className={`${colors.bg} ${colors.text} ${colors.border} border px-3 py-1 text-sm font-semibold`}>
        {label} Risk
      </Badge>
    </div>
  );
}

// ─── Loading skeleton ─────────────────────────────────────────────────────────
function DashboardSkeleton({ email }: { email?: string }) {
  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-8 animate-pulse">
      <div className="flex items-center gap-3 text-muted-foreground text-sm">
        <Skeleton className="h-8 w-8 rounded-lg" />
        <Skeleton className="h-4 w-48" />
      </div>
      <Card className="border-white/5 bg-white/[0.03]">
        <CardContent className="p-6">
          <div className="flex flex-col md:flex-row gap-8 items-center md:items-start">
            <Skeleton className="w-36 h-36 rounded-full" />
            <div className="flex-1 space-y-3 w-full">
              <div className="flex flex-col sm:flex-row items-center gap-4">
                <Skeleton className="h-20 w-20 rounded-full shrink-0" />
                <div className="space-y-2">
                  <Skeleton className="h-4 w-24" />
                  <Skeleton className="h-6 w-64" />
                </div>
              </div>
              <div className="flex gap-4 pt-2">
                <Skeleton className="h-16 w-28 rounded-xl" />
                <Skeleton className="h-16 w-28 rounded-xl" />
                <Skeleton className="h-16 w-28 rounded-xl" />
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[1, 2, 3].map(i => (
          <Card key={i} className="border-white/5 bg-white/[0.03]">
            <CardContent className="p-5 space-y-3">
              <Skeleton className="h-5 w-32" />
              <Skeleton className="h-10 w-16" />
              <Skeleton className="h-4 w-full" />
            </CardContent>
          </Card>
        ))}
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {[1, 2, 3, 4, 5, 6].map(i => (
          <Card key={i} className="border-white/5 bg-white/[0.03]">
            <CardContent className="p-5 space-y-3">
              <div className="flex items-center gap-3">
                <Skeleton className="w-12 h-12 rounded-xl" />
                <div className="space-y-2 flex-1">
                  <Skeleton className="h-4 w-24" />
                  <Skeleton className="h-3 w-32" />
                </div>
              </div>
              <Skeleton className="h-8 w-full" />
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function DashboardClient({ searchId }: { searchId: string }) {
  const [status, setStatus] = useState<"pending" | "processing" | "completed" | "failed">("pending");
  const [data, setData] = useState<any>(null);
  const [email, setEmail] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [progress, setProgress] = useState<number>(0);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [deepScanningHandles, setDeepScanningHandles] = useState<Record<string, boolean>>({});
  const [activeTab, setActiveTab] = useState<"dossier" | "graph" | "timeline" | "geo" | "evidence">("dossier");
  const [addToCaseOpen, setAddToCaseOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [reportBuilderOpen, setReportBuilderOpen] = useState(false);
  const [rescanning, setRescanning] = useState(false);
  const [diffResult, setDiffResult] = useState<any | null>(null);
  const deepScanAbortRef = useRef<AbortController | null>(null);
  const router = useRouter();

  useEffect(() => {
    const controller = new AbortController();
    let intervalId: ReturnType<typeof setInterval> | null = null;
    let cancelled = false;

    const stopPolling = () => {
      if (intervalId !== null) {
        clearInterval(intervalId);
        intervalId = null;
      }
    };

    const fetchFinalResults = async () => {
      const res = await apiFetch(`/api/v1/search/${searchId}/results`, {
        signal: controller.signal,
      });
      if (!res.ok) {
        if (res.status === 401) throw new Error("Authentication required to view this search.");
        if (res.status === 403) throw new Error("You are not authorized to view this search.");
        if (res.status === 404) throw new Error("Search not found.");
        throw new Error(`Failed to load results (HTTP ${res.status})`);
      }
      const json = await res.json();
      if (cancelled) return;
      if (json.email) setEmail(json.email);
      if (json.status === "failed") {
        setError(json.error || "Search failed.");
        setStatus("failed");
        return;
      }
      if (json.results) {
        setData(json.results);
      }
      setStatus("completed");
      setProgress(100);
      setStreaming(false);
    };

    const checkStatus = async () => {
      try {
        const res = await apiFetch(`/api/v1/search/${searchId}/status`, {
          signal: controller.signal,
        });
        if (!res.ok) {
          if (res.status === 401) throw new Error("Authentication required to view this search.");
          if (res.status === 403) throw new Error("You are not authorized to view this search.");
          if (res.status === 404) throw new Error("Search not found.");
          throw new Error(`HTTP ${res.status}`);
        }
        const json = await res.json();
        if (cancelled) return;

        setEmail(json.email || "");
        const nextStatus = json.status as "pending" | "processing" | "completed" | "failed";

        if (nextStatus === "completed") {
          stopPolling();
          await fetchFinalResults();
        } else if (nextStatus === "failed") {
          stopPolling();
          setError(json.error_message || "Search failed.");
          setStatus("failed");
        } else {
          setStatus(nextStatus);
        }
      } catch (e: any) {
        if (e?.name === "AbortError" || cancelled) return;
        stopPolling();
        setError(e?.message || "Failed to fetch search status.");
        setStatus("failed");
      }
    };

    const startPollingFallback = () => {
      if (cancelled || intervalId !== null) return;
      setStreaming(false);
      checkStatus();
      intervalId = setInterval(checkStatus, 2000);
    };

    setStreaming(true);
    streamSearchEvents(searchId, {
      sinceSeq: 0,
      signal: controller.signal,
      onEvent: (ev) => {
        if (cancelled) return;
        if (ev.event === "partial_results" && ev.data) {
          setData(ev.data);
          if (ev.data.target || ev.data.email) {
            setEmail(ev.data.target || ev.data.email);
          }
          setStatus((prev) => (prev === "completed" ? "completed" : "processing"));
        } else if (ev.event === "module_progress" && ev.data?.module) {
          useWorkspaceStore.getState().upsertModuleProgress(searchId, ev.data);
        } else if (ev.event === "pivot_discovered" && Array.isArray(ev.data?.pivots)) {
          setData((prev: any) => {
            if (!prev) return prev;
            return { ...prev, pivots: ev.data.pivots };
          });
        } else if (ev.event === "resolved" && ev.data) {
          setData((prev: any) => {
            if (!prev) return prev;
            return {
              ...prev,
              social_profiles: ev.data.social_profiles ?? prev.social_profiles,
              identity_graph: ev.data.identity_graph ?? prev.identity_graph,
            };
          });
        } else if (ev.event === "stage" && ev.data) {
          const nextStage = ev.data.stage as string;
          setStage(nextStage);
          if (typeof ev.data.progress === "number") {
            setProgress(ev.data.progress);
          }
          if (nextStage === "completed") {
            setStatus("completed");
            setStreaming(false);
          } else if (nextStage === "failed") {
            setError(ev.data.error || "Search failed.");
            setStatus("failed");
            setStreaming(false);
          } else {
            setStatus("processing");
          }
        }
      },
      onFallbackToPolling: startPollingFallback,
    });

    return () => {
      cancelled = true;
      stopPolling();
      controller.abort();
      deepScanAbortRef.current?.abort();
    };
  }, [searchId]);

  // ─── Error / Failed ──────────────────────────────────────────────────────
  if (status === "failed") {
    return (
      <div className="flex flex-col items-center justify-center min-h-[60vh] gap-4 text-center px-4">
        <div className="w-16 h-16 rounded-full bg-red-500/10 flex items-center justify-center">
          <AlertCircle className="w-8 h-8 text-red-400" />
        </div>
        <h2 className="text-xl font-bold">Search Failed</h2>
        <p className="text-muted-foreground max-w-md">{error || "An unexpected error occurred."}</p>
        <Button variant="outline" onClick={() => router.push("/")} className="gap-2">
          <ArrowLeft className="w-4 h-4" /> New Search
        </Button>
      </div>
    );
  }

  // ─── Loading / Processing (before Wave 1 partial results arrive) ─────────
  if (!data && (status === "pending" || status === "processing")) {
    return (
      <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
        <div className="flex items-center gap-3 text-indigo-400">
          <Loader variant="scramble" size={28} className="text-indigo-400" />
          <span className="text-sm font-medium">
            {status === "pending" ? "Queuing search…" : `Running Wave 1 OSINT modules for ${email || searchId}…`}
          </span>
        </div>
        <DashboardSkeleton email={email} />
      </div>
    );
  }

  if (!data) {
    return null;
  }

  // ─── Data ready ──────────────────────────────────────────────────────────
  const {
    risk, breaches = [], domain, gravatar, github, google_data,
    pgp, keybase, pivots = [], social_profiles = [], dorks = [],
    professional, public_records, identity_graph, phone, errors = {},
    profiles = [], real_photos = [], accounts = [], module_statuses = [],
  } = data;

  const {
    resultQuery,
    resultCategory,
    confidenceFilter,
    moduleProgress,
  } = useWorkspaceStore();

  const liveModules: Record<string, ModuleProgressItem> = {
    ...(module_statuses || []).reduce((acc: Record<string, ModuleProgressItem>, m: any) => {
      acc[m.module] = {
        module: m.module,
        status: m.state === "ok" ? "completed" : m.state === "timeout" ? "error" : m.state,
        duration_ms: m.duration_ms,
        findings_count: m.items_found ?? 0,
      };
      return acc;
    }, {}),
    ...(moduleProgress[searchId] || {}),
  };

  const qLower = resultQuery.trim().toLowerCase();
  const matchesFilterText = (val: any) =>
    !qLower || JSON.stringify(val).toLowerCase().includes(qLower);
  const matchesConfidence = (item: any) => {
    if (confidenceFilter === "all") return true;
    const conf = (item?.confidence || item?.bucket || "").toString().toLowerCase();
    return conf === confidenceFilter;
  };

  const showCategory = (cat: string) => resultCategory === "all" || resultCategory === cat;

  const filteredBreaches = showCategory("breaches")
    ? breaches.filter((b: any) => matchesFilterText(b))
    : [];
  const filteredConfidentSocials = showCategory("profiles")
    ? social_profiles.filter((sp: any) => sp.bucket !== "possible" && matchesFilterText(sp) && matchesConfidence(sp))
    : [];
  const filteredPossibleSocials = showCategory("profiles")
    ? social_profiles.filter((sp: any) => sp.bucket === "possible" && matchesFilterText(sp) && matchesConfidence(sp))
    : [];

  const confidentSocials = filteredConfidentSocials;
  const possibleSocials = filteredPossibleSocials;
  const errorEntries = Object.entries(errors || {});

  const handleExportJson = () => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `nexusprobe-${(data?.target || data?.email || searchId).replace(/[^a-zA-Z0-9._-]/g, "_")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleRescan = async () => {
    setRescanning(true);
    try {
      const targetVal = data?.target || data?.email || "";
      const tType = data?.target_type || "email";
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify({
          query: targetVal,
          target_type: tType,
          force_refresh: true,
          ...(tType === "email" ? { email: targetVal.toLowerCase() } : {}),
        }),
      });
      const json = await res.json();
      if (!res.ok || !json.success) {
        throw new Error(json.error || json.detail || "Re-scan failed");
      }
      router.push(`/dashboard/${json.search_id}`);
    } catch (err: any) {
      toast.error(err.message || "Re-scan failed");
      setRescanning(false);
    }
  };

  const handleComparePrevious = async () => {
    try {
      const res = await apiFetch(`/api/v1/search/${searchId}/diff/previous`);
      const json = await res.json();
      if (!res.ok) {
        toast.info(json.detail || "No previous completed scan found for this target.");
        return;
      }
      setDiffResult(json);
    } catch {
      toast.error("Failed to load scan diff.");
    }
  };

  const displayTarget = data?.target || data?.email || "";
  const targetTypeLabel = (data?.target_type || "email").toUpperCase();
  const riskColors = risk ? getRiskColor(risk.score) : null;
  const foundAccountCount = profiles.length;
  const breachCount = breaches.length;

  const handlePivotSearch = async (pivotValue: string, pivotType: string) => {
    const mappedType =
      pivotType === "email" ? "email" : pivotType === "name" ? "name" : "username";
    try {
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify({
          query: pivotValue,
          target_type: mappedType,
          ...(mappedType === "email" ? { email: pivotValue } : {}),
        }),
      });
      const json = await res.json();
      if (res.ok && json.success && json.search_id) {
        router.push(`/dashboard/${json.search_id}`);
      }
    } catch {
      // ignore navigation error
    }
  };

  // Resolve the best available profile image from the scan result
  const avatarUrl =
    data?.primary_avatar ||
    data?.google?.avatar_url ||
    data?.google_data?.avatar_url ||
    data?.github?.avatar_url ||
    data?.gravatar?.avatar_url ||
    null;

  const handleDeepScanPivot = async (handle: string) => {
    const clean = handle.replace(/^@/, "").trim();
    if (!clean || deepScanningHandles[clean]) return;

    setDeepScanningHandles((prev) => ({ ...prev, [clean]: true }));
    try {
      const res = await apiFetch(`/api/v1/search/${searchId}/pivot`, {
        method: "POST",
        body: JSON.stringify({ handle: clean, include_maigret: true }),
      });
      const json = await res.json();
      if (!res.ok) {
        setDeepScanningHandles((prev) => ({ ...prev, [clean]: false }));
        return;
      }

      deepScanAbortRef.current?.abort();
      const dsController = new AbortController();
      deepScanAbortRef.current = dsController;
      setStreaming(true);

      await streamSearchEvents(searchId, {
        sinceSeq: json.stream_from_seq ?? 0,
        signal: dsController.signal,
        onEvent: (ev) => {
          if (ev.event === "partial_results" && ev.data) {
            setData(ev.data);
          } else if (ev.event === "stage") {
            setStage(ev.data?.stage || null);
            if (ev.data?.stage === "deep_scan_completed" || ev.data?.stage === "failed") {
              setDeepScanningHandles((prev) => ({ ...prev, [clean]: false }));
              setStreaming(false);
            }
          }
        },
        onFallbackToPolling: () => {
          setDeepScanningHandles((prev) => ({ ...prev, [clean]: false }));
          setStreaming(false);
        },
      });
    } catch {
      setDeepScanningHandles((prev) => ({ ...prev, [clean]: false }));
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-10">

      {/* ── Back button & Live Pipeline Stepper ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <button
          onClick={() => router.push("/")}
          className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors group"
        >
          <ArrowLeft className="w-4 h-4 group-hover:-translate-x-0.5 transition-transform" />
          New Search
        </button>

        {(streaming || status === "processing") && (
          <div className="flex flex-wrap items-center gap-2 text-xs bg-indigo-500/10 border border-indigo-500/20 px-3 py-1.5 rounded-full">
            <Loader variant="scramble" size={20} className="text-indigo-400" />
            <span className="text-indigo-300 font-medium">
              {stage === "wave1_started" && "Wave 1: Seed Lookup"}
              {stage === "pivots_extracted" && "Extracting Pivots"}
              {stage === "wave2_started" && "Wave 2: Social & SERP Fan-Out"}
              {stage === "public_records" && "Checking Public Records & Archives"}
              {stage === "professional_enrichment" && "Enriching Professional Profile"}
              {stage === "maigret_started" && "Wave 3: Maigret Broad Scan"}
              {stage === "deep_scan_started" && "Running Deep Scan"}
              {!stage && "Streaming Live Results…"}
            </span>
            {progress > 0 && <span className="text-indigo-400/80 font-mono">{progress}%</span>}
          </div>
        )}
      </div>

      {/* ═══════════════════════════════════════════════════════════════════ */}
      {/* HERO — Email + Risk Gauge + Summary Stats                          */}
      {/* ═══════════════════════════════════════════════════════════════════ */}
      <Card className="border-white/5 bg-white/[0.03] backdrop-blur-xl overflow-hidden">
        <CardContent className="p-6 md:p-8">
          <div className="flex flex-col md:flex-row gap-8 items-center">
            {/* Risk Gauge */}
            {risk && <RiskGauge score={risk.score} label={risk.label} />}

            {/* Email + Stats */}
            <div className="flex-1 space-y-4 text-center md:text-left">
              <div className="flex flex-col sm:flex-row items-center gap-4">
                {avatarUrl ? (
                  <img
                    src={avatarUrl}
                    alt={`${data?.email || "Target"} profile`}
                    referrerPolicy="no-referrer"
                    crossOrigin="anonymous"
                    className="h-20 w-20 rounded-full object-cover border-2 border-cyan-500/40 shadow-md shrink-0"
                    onError={(e) => {
                      // Fallback if the image URL expires or blocks hotlinking
                      e.currentTarget.style.display = "none";
                    }}
                  />
                ) : (
                  <div className="h-20 w-20 rounded-full bg-slate-800 flex items-center justify-center text-slate-400 font-bold text-xl border border-slate-700 shrink-0">
                    {data?.email?.[0]?.toUpperCase() || "?"}
                  </div>
                )}
                <div>
                  <div className="flex items-center justify-center md:justify-start gap-2 mb-1">
                    <p className="text-xs text-muted-foreground uppercase tracking-widest">Investigating</p>
                    <Badge variant="outline" className="text-[10px] px-2 py-0 border-indigo-500/30 text-indigo-300 bg-indigo-500/10">
                      {targetTypeLabel}
                    </Badge>
                  </div>
                  <h1 className="text-2xl md:text-3xl font-black tracking-tight font-mono text-slate-100 break-all">
                    {displayTarget}
                  </h1>
                </div>
              </div>
              <div className="flex flex-wrap gap-3 justify-center md:justify-start">
                <StatPill
                  icon={<Eye className="w-4 h-4" />}
                  label="Accounts Found"
                  value={foundAccountCount}
                  color="text-indigo-400"
                  bg="bg-indigo-500/10"
                />
                <StatPill
                  icon={<ShieldX className="w-4 h-4" />}
                  label="Breaches"
                  value={breachCount}
                  color={breachCount > 0 ? "text-red-400" : "text-emerald-400"}
                  bg={breachCount > 0 ? "bg-red-500/10" : "bg-emerald-500/10"}
                />
                <StatPill
                  icon={<Database className="w-4 h-4" />}
                  label="Domain Intel"
                  value={domain ? "Yes" : "No"}
                  color="text-cyan-400"
                  bg="bg-cyan-500/10"
                />
              </div>
              {/* Risk breakdown badges */}
              {risk?.breakdown && Object.keys(risk.breakdown).length > 0 && (
                <div className="flex flex-wrap gap-2 justify-center md:justify-start">
                  {Object.entries(risk.breakdown).map(([k, v]) => (
                    <span key={k} className="text-xs px-2 py-0.5 rounded-full bg-white/5 text-muted-foreground">
                      {k}: <strong className="text-foreground">{String(v)}</strong>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* ── 3-Tab Switcher ── */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-3 print:hidden">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab("dossier")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all border ${activeTab === "dossier"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
          >
            <Eye className="w-3.5 h-3.5" />
            Dossier
            <span className="px-1.5 py-0.5 rounded-full bg-white/10 text-[10px]">
              {confidentSocials.length + (professional ? 1 : 0)}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("graph")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all border ${activeTab === "graph"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
          >
            <Network className="w-3.5 h-3.5" />
            Identity Graph
            <span className="px-1.5 py-0.5 rounded-full bg-white/10 text-[10px]">
              {identity_graph?.nodes?.length ?? 0}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("timeline")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all border ${activeTab === "timeline"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
          >
            <Clock className="w-3.5 h-3.5" />
            Timeline
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("geo")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all border ${activeTab === "geo"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
          >
            <MapPin className="w-3.5 h-3.5" />
            Geo Map
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("evidence")}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all border ${activeTab === "evidence"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
          >
            <FileWarning className="w-3.5 h-3.5" />
            Possible & Raw Evidence
            <span className="px-1.5 py-0.5 rounded-full bg-white/10 text-[10px]">
              {possibleSocials.length + errorEntries.length}
            </span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <AddToWatchlistButton
            targetValue={displayTarget}
            targetType={data?.target_type || "email"}
            lastSearchId={searchId}
          />
          <Button variant="outline" size="sm" onClick={() => router.push(`/protect/${searchId}`)} className="gap-1.5 text-xs text-emerald-300 border-emerald-500/30">
            <ShieldCheck className="w-3.5 h-3.5" /> Protect
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShareOpen(true)} className="gap-1.5 text-xs">
            <Share2 className="w-3.5 h-3.5" /> Share
          </Button>
          <Button variant="outline" size="sm" onClick={() => setReportBuilderOpen(true)} className="gap-1.5 text-xs">
            <FileText className="w-3.5 h-3.5" /> Custom Report
          </Button>
          <Button variant="outline" size="sm" onClick={() => setAddToCaseOpen(true)} className="gap-1.5 text-xs">
            <FolderPlus className="w-3.5 h-3.5" /> Add to Case
          </Button>
          <Button variant="outline" size="sm" onClick={handleRescan} disabled={rescanning} className="gap-1.5 text-xs">
            <RefreshCw className={`w-3.5 h-3.5 ${rescanning ? "animate-spin" : ""}`} /> Re-Scan
          </Button>
          <Button variant="outline" size="sm" onClick={handleComparePrevious} className="gap-1.5 text-xs">
            <GitCompare className="w-3.5 h-3.5" /> Compare Prev
          </Button>
          <Button variant="outline" size="sm" onClick={handleExportJson} className="gap-1.5 text-xs">
            <Download className="w-3.5 h-3.5" /> Export JSON
          </Button>
          <a
            href={`/api/v1/export/${searchId}/pdf`}
            target="_blank"
            rel="noopener noreferrer"
            className={buttonVariants({ variant: "outline", size: "sm", className: "gap-1.5 text-xs" })}
          >
            <FileText className="w-3.5 h-3.5" /> Export PDF
          </a>
          <Button variant="outline" size="sm" onClick={() => window.print()} className="gap-1.5 text-xs">
            <Printer className="w-3.5 h-3.5" /> Print
          </Button>
        </div>
      </div>

      {diffResult && (
        <Card className="border-indigo-500/30 bg-indigo-500/[0.05] print:hidden">
          <CardContent className="p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <GitCompare className="w-4 h-4 text-indigo-400" />
                <span className="font-semibold text-sm">Changes Since Previous Scan</span>
                <Badge variant="outline" className="text-[10px]">
                  Risk Δ {diffResult.risk_delta >= 0 ? `+${diffResult.risk_delta}` : diffResult.risk_delta}
                </Badge>
              </div>
              <Button size="sm" variant="ghost" onClick={() => setDiffResult(null)}>Close</Button>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-2 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Profiles</p>
                <p className="text-base font-bold text-emerald-400">+{diffResult.added_profiles?.length ?? 0}</p>
              </div>
              <div className="p-2 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Breaches</p>
                <p className="text-base font-bold text-red-400">+{diffResult.added_breaches?.length ?? 0}</p>
              </div>
              <div className="p-2 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Pivots</p>
                <p className="text-base font-bold text-indigo-400">+{diffResult.added_pivots?.length ?? 0}</p>
              </div>
              <div className="p-2 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Public Recs</p>
                <p className="text-base font-bold text-amber-400">+{diffResult.added_public_records?.length ?? 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      <ModuleProgressMatrix
        modules={liveModules}
        isScanning={streaming || status === "processing"}
      />

      {activeTab === "dossier" && (
        <>
          <ResultFilterBar />

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* PROFILE PHOTOS GRID — Only real person photos                       */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {real_photos.length > 0 && (
            <section className="space-y-4">
              <SectionHeader icon={<Eye className="w-5 h-5" />} title="Profile Photos" />
              <div className="flex flex-wrap gap-5">
                {real_photos.map((av: any, idx: number) => {
                  const isHttp = typeof av.url === "string" && /^https?:\/\//i.test(av.url);
                  return (
                    <div key={idx} className="flex flex-col items-center gap-2">
                      <div className="relative group">
                        <div className="w-20 h-20 rounded-2xl overflow-hidden border-2 border-white/10 shadow-lg group-hover:border-indigo-500/50 transition-all duration-200 group-hover:scale-105">
                          <img
                            src={av.url}
                            alt={av.platform}
                            className="w-full h-full object-cover"
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).src = `https://ui-avatars.com/api/?name=${encodeURIComponent(av.platform)}&background=1f2937&color=6b7280&size=80`;
                            }}
                          />
                        </div>
                        <Badge className="absolute -bottom-2 left-1/2 -translate-x-1/2 text-[9px] px-1.5 py-0.5 bg-background border border-white/10 whitespace-nowrap">
                          {av.platform}
                        </Badge>
                      </div>
                      {isHttp && (
                        <div className="flex items-center gap-1 pt-1 text-[10px] text-muted-foreground print:hidden">
                          <a
                            href={`https://lens.google.com/uploadbyurl?url=${encodeURIComponent(av.url)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-1.5 py-0.5 rounded bg-white/5 hover:bg-white/10 hover:text-foreground"
                            title="Reverse search on Google Lens"
                          >
                            Lens
                          </a>
                          <a
                            href={`https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:${encodeURIComponent(av.url)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-1.5 py-0.5 rounded bg-white/5 hover:bg-white/10 hover:text-foreground"
                            title="Reverse search on Bing Visual"
                          >
                            Bing
                          </a>
                          <a
                            href={`https://yandex.com/images/search?rpt=imageview&url=${encodeURIComponent(av.url)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-1.5 py-0.5 rounded bg-white/5 hover:bg-white/10 hover:text-foreground"
                            title="Reverse search on Yandex"
                          >
                            Yandex
                          </a>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* PHONE INTELLIGENCE                                                   */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {phone && (
            <section className="space-y-4">
              <SectionHeader icon={<Phone className="w-5 h-5 text-emerald-400" />} title="Phone Intelligence" />
              <Card className="border-white/5 bg-white/[0.03]">
                <CardContent className="p-6 grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-4 text-xs">
                  <div>
                    <p className="text-muted-foreground">E.164</p>
                    <p className="font-mono font-semibold text-sm">{phone.e164 || phone.raw}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Status</p>
                    <Badge variant="outline" className={`mt-0.5 text-[10px] ${phone.valid ? "border-emerald-500/30 text-emerald-300" : "border-red-500/30 text-red-300"}`}>
                      {phone.valid ? "Valid" : "Invalid"}
                    </Badge>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Region</p>
                    <p className="font-semibold">{phone.region || "Unknown"}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Carrier</p>
                    <p className="font-semibold">{phone.carrier || "Unknown"}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Line Type</p>
                    <p className="font-mono font-semibold">{phone.line_type || "UNKNOWN"}</p>
                  </div>
                  {phone.timezones?.length > 0 && (
                    <div className="col-span-full">
                      <p className="text-muted-foreground">Timezones</p>
                      <p className="font-mono text-slate-300">{phone.timezones.join(", ")}</p>
                    </div>
                  )}
                </CardContent>
              </Card>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* GITHUB PROFILE CARD                                                 */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {github?.found && (
            <section className="space-y-4">
              <SectionHeader icon={<FontAwesomeIcon icon={faGithub} className="w-5 h-5" />} title="GitHub Profile" />
              <Card className="border-white/5 bg-white/[0.03] overflow-hidden group hover:border-white/10 transition-all">
                <CardContent className="p-6">
                  <div className="flex flex-col md:flex-row gap-6">
                    {/* Avatar */}
                    {github.avatar_url && (
                      <a href={github.html_url} target="_blank" rel="noopener noreferrer" className="shrink-0">
                        <img
                          src={github.avatar_url}
                          alt={github.username}
                          className="w-20 h-20 rounded-2xl border-2 border-white/10 hover:border-indigo-500/50 transition-colors"
                        />
                      </a>
                    )}
                    {/* Info */}
                    <div className="flex-1 space-y-3">
                      <div className="flex items-start justify-between flex-wrap gap-2">
                        <div>
                          <h3 className="text-xl font-bold">{github.name || github.username}</h3>
                          <p className="text-sm font-mono text-muted-foreground">@{github.username}</p>
                        </div>
                        {github.html_url && (
                          <a href={github.html_url} target="_blank" rel="noopener noreferrer"
                            className={buttonVariants({ variant: "outline", size: "sm", className: "gap-1.5" })}>
                            View Profile <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </div>
                      {github.bio && <p className="text-sm text-muted-foreground italic">"{github.bio}"</p>}

                      {/* Stat grid */}
                      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {github.followers != null && (
                          <MiniStat icon={<Users className="w-3.5 h-3.5" />} label="Followers" value={github.followers} />
                        )}
                        {github.public_repos != null && (
                          <MiniStat icon={<Code2 className="w-3.5 h-3.5" />} label="Repos" value={github.public_repos} />
                        )}
                        {github.location && (
                          <MiniStat icon={<MapPin className="w-3.5 h-3.5" />} label="Location" value={github.location} />
                        )}
                        {github.company && (
                          <MiniStat icon={<Building2 className="w-3.5 h-3.5" />} label="Company" value={github.company} />
                        )}
                      </div>

                      {/* Extras */}
                      <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                        {github.blog && (
                          <a href={github.blog.startsWith("http") ? github.blog : `https://${github.blog}`}
                            target="_blank" rel="noopener noreferrer"
                            className="flex items-center gap-1 hover:text-indigo-400 transition-colors">
                            <Link2 className="w-3 h-3" /> {github.blog}
                          </a>
                        )}
                        {github.created_at && (
                          <span className="flex items-center gap-1">
                            <Calendar className="w-3 h-3" /> Joined {github.created_at?.slice(0, 10)}
                          </span>
                        )}
                      </div>

                      {/* Top Repos */}
                      {github.top_repos?.length > 0 && (
                        <div className="space-y-2 pt-1">
                          <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest">Top Repositories</p>
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                            {github.top_repos.map((repo: any) => (
                              <a key={repo.name} href={repo.url} target="_blank" rel="noopener noreferrer"
                                className="flex flex-col gap-1 p-3 rounded-xl bg-white/5 hover:bg-white/10 border border-white/5 hover:border-indigo-500/30 transition-all text-sm">
                                <span className="font-semibold truncate">{repo.name}</span>
                                {repo.description && <span className="text-xs text-muted-foreground line-clamp-2">{repo.description}</span>}
                                <div className="flex items-center gap-2 mt-auto pt-1 text-xs text-muted-foreground">
                                  {repo.language && <span className="px-1.5 py-0.5 rounded bg-white/5">{repo.language}</span>}
                                  <span className="flex items-center gap-0.5"><Star className="w-3 h-3" />{repo.stars}</span>
                                </div>
                              </a>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* GOOGLE ECOSYSTEM                                                     */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {google_data?.found && (
            <section className="space-y-4">
              <SectionHeader icon={<FontAwesomeIcon icon={faGoogle} className="w-5 h-5" />} title="Google Ecosystem" />
              <Card className="border-white/5 bg-white/[0.03]">
                <CardContent className="p-6 space-y-4">
                  <div className="flex items-center gap-4">
                    {google_data.avatar_url && (
                      <img src={google_data.avatar_url} alt="Google" className="w-14 h-14 rounded-full border-2 border-red-500/20" />
                    )}
                    <div>
                      <p className="font-semibold">Google Account Detected</p>
                      {google_data.user_id && (
                        <p className="text-xs font-mono text-muted-foreground">{google_data.user_id}</p>
                      )}
                      <div className="flex gap-2 mt-1">
                        {google_data.local_guide && (
                          <Badge className="bg-yellow-500/10 text-yellow-400 border border-yellow-500/30 text-xs">
                            <Star className="w-3 h-3 mr-1 fill-yellow-400" /> Local Guide
                          </Badge>
                        )}
                      </div>
                    </div>
                  </div>
                  {google_data.active_apps?.length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest mb-2">Active Google Apps</p>
                      <div className="flex flex-wrap gap-2">
                        {google_data.active_apps.map((app: string) => (
                          <Badge key={app} variant="outline" className="text-xs bg-red-500/10 text-red-400 border-red-500/20">{app}</Badge>
                        ))}
                      </div>
                    </div>
                  )}
                  {google_data.maps_reviews?.length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest mb-2">Maps Reviews</p>
                      <div className="space-y-2">
                        {google_data.maps_reviews.map((rev: any, idx: number) => (
                          <div key={idx} className="p-3 rounded-xl bg-white/5 text-sm">
                            <div className="flex items-center justify-between mb-1">
                              <span className="flex items-center gap-1 font-medium"><MapPin className="w-3 h-3" />{rev.location}</span>
                              {rev.rating != null && (
                                <span className="flex items-center gap-1 text-yellow-400"><Star className="w-3 h-3 fill-yellow-400" />{rev.rating}</span>
                              )}
                            </div>
                            {rev.comment && <p className="text-muted-foreground italic text-xs">"{rev.comment}"</p>}
                            {rev.date && <p className="text-xs text-muted-foreground/60 mt-1">{rev.date}</p>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {!google_data.active_apps?.length && !google_data.maps_reviews?.length && (
                    <p className="text-sm text-muted-foreground">Google account confirmed. No public Maps or app activity found.</p>
                  )}
                </CardContent>
              </Card>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* REGISTERED ACCOUNTS GRID                                            */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          <section className="space-y-4">
            <SectionHeader
              icon={<Globe className="w-5 h-5" />}
              title={`Registered Accounts`}
              count={profiles.length}
            />
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {profiles.length > 0 ? (
                profiles.map((acc: any, index: number) => (
                  <Card
                    key={index}
                    className="group border-white/5 bg-white/[0.03] hover:border-white/10 hover:bg-white/[0.06] transition-all duration-200 overflow-hidden"
                  >
                    <CardHeader className="pb-3 pt-5 px-5">
                      <div className="flex items-start justify-between">
                        <div className="flex items-center gap-3">
                          {/* Avatar / Icon */}
                          <div className="w-12 h-12 rounded-xl bg-white/5 border border-white/10 flex items-center justify-center text-muted-foreground overflow-hidden shrink-0">
                            {acc.avatar_url ? (
                              <img
                                src={acc.avatar_url}
                                alt={acc.platform}
                                className="w-full h-full object-cover"
                                onError={(e) => {
                                  const el = e.currentTarget as HTMLImageElement;
                                  el.style.display = "none";
                                  el.parentElement!.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`;
                                }}
                              />
                            ) : (
                              getPlatformIcon(acc.platform)
                            )}
                          </div>
                          <div>
                            <CardTitle className="text-base leading-tight">{acc.platform}</CardTitle>
                            {acc.details?.category && (
                              <p className="text-xs text-muted-foreground capitalize">{acc.details.category}</p>
                            )}
                          </div>
                        </div>
                        <Badge variant="secondary" className="text-[10px] shrink-0 bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          <CheckCircle2 className="w-2.5 h-2.5 mr-1" />Active
                        </Badge>
                      </div>
                    </CardHeader>

                    <CardContent className="px-5 pb-5 space-y-3">
                      {acc.username && (
                        <div className="text-xs font-mono bg-white/5 px-3 py-1.5 rounded-lg text-muted-foreground">
                          @{acc.username}
                        </div>
                      )}

                      {acc.details && (
                        <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs text-muted-foreground">
                          {acc.details.followers != null && (
                            <div className="flex items-center gap-1">
                              <Users className="w-3 h-3" />
                              <span>{acc.details.followers.toLocaleString()} followers</span>
                            </div>
                          )}
                          {acc.details.company && (
                            <div className="flex items-center gap-1">
                              <Building2 className="w-3 h-3" />
                              <span className="truncate">{acc.details.company}</span>
                            </div>
                          )}
                          {acc.details.location && (
                            <div className="flex items-center gap-1">
                              <MapPin className="w-3 h-3" />
                              <span className="truncate">{acc.details.location}</span>
                            </div>
                          )}
                          {acc.details.public_repos != null && (
                            <div className="flex items-center gap-1">
                              <Code2 className="w-3 h-3" />
                              <span>{acc.details.public_repos} repos</span>
                            </div>
                          )}
                          {acc.details.type && acc.details.type !== "Registered" && (
                            <div className="col-span-2 text-xs text-indigo-400">{acc.details.type}</div>
                          )}
                        </div>
                      )}

                      {acc.url && (
                        <a
                          href={acc.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={buttonVariants({ variant: "outline", size: "sm", className: "w-full text-xs gap-1.5 mt-1" })}
                        >
                          View Profile <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </CardContent>
                  </Card>
                ))
              ) : (
                <Card className="col-span-full border-white/5 bg-white/[0.03]">
                  <CardContent className="p-12 text-center">
                    <Globe className="w-10 h-10 text-muted-foreground/30 mx-auto mb-3" />
                    <p className="text-muted-foreground">No registered accounts found for this email.</p>
                  </CardContent>
                </Card>
              )}
            </div>
          </section>

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* DATA BREACHES                                                        */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          <section className="space-y-4">
            <SectionHeader
              icon={<ShieldX className="w-5 h-5 text-red-400" />}
              title="Data Breaches"
              count={breachCount}
              countColor={breachCount > 0 ? "bg-red-500/20 text-red-400" : undefined}
            />
            {filteredBreaches.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {filteredBreaches.map((b: any, idx: number) => (
                  <Card key={idx} className="border-red-500/10 bg-red-500/[0.03] hover:border-red-500/20 transition-all">
                    <CardContent className="p-5 space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="font-semibold">{b.name}</p>
                          {b.domain && <p className="text-xs text-muted-foreground">{b.domain}</p>}
                        </div>
                        <div className="text-right shrink-0">
                          {b.breach_date && (
                            <Badge variant="outline" className="text-xs border-red-500/20 text-red-400">
                              {b.breach_date.slice(0, 10)}
                            </Badge>
                          )}
                        </div>
                      </div>
                      {b.data_classes?.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {b.data_classes.map((dc: string) => (
                            <span key={dc} className="text-[10px] px-2 py-0.5 rounded-full bg-red-500/10 text-red-300 border border-red-500/10">
                              {dc}
                            </span>
                          ))}
                        </div>
                      )}
                      {b.pwn_count && (
                        <p className="text-xs text-muted-foreground">
                          {b.pwn_count.toLocaleString()} accounts affected
                        </p>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>
            ) : (
              <Card className="border-emerald-500/10 bg-emerald-500/[0.03]">
                <CardContent className="p-6 flex items-center gap-3">
                  <ShieldCheck className="w-8 h-8 text-emerald-400 shrink-0" />
                  <div>
                    <p className="font-semibold text-emerald-400">No Breaches Found</p>
                    <p className="text-sm text-muted-foreground">This email was not found in any known data breaches.</p>
                  </div>
                </CardContent>
              </Card>
            )}
          </section>

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* DISCOVERED PIVOTS                                                    */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {pivots.length > 0 && (
            <section className="space-y-4">
              <SectionHeader
                icon={<GitBranch className="w-5 h-5 text-indigo-400" />}
                title="Discovered Pivots"
                count={pivots.length}
                countColor="bg-indigo-500/15 text-indigo-300"
              />
              <Card className="border-white/5 bg-white/[0.03]">
                <CardContent className="p-5 flex flex-wrap gap-2.5">
                  {pivots.map((p: any, idx: number) => {
                    const isClickable = p.pivot_type === "username" || p.pivot_type === "name" || p.pivot_type === "email";
                    const isUsername = p.pivot_type === "username";
                    const isScanning = Boolean(deepScanningHandles[p.value]);
                    const confStyle =
                      p.confidence === "high"
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                        : p.confidence === "medium"
                          ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                          : "border-white/10 bg-white/5 text-muted-foreground";
                    return (
                      <div
                        key={`${p.pivot_type}-${p.value}-${idx}`}
                        title={`Source: ${p.source} (${p.confidence} confidence)`}
                        className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs ${confStyle}`}
                      >
                        <span className="uppercase text-[10px] opacity-70 font-semibold">{p.pivot_type}</span>
                        <span className="font-mono font-semibold">{p.value}</span>
                        <span className="text-[10px] opacity-60">• {p.source}</span>
                        {isUsername && (
                          p.deep_scanned ? (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200 text-[10px] font-semibold">
                              <CheckCircle2 className="w-3 h-3" /> Deep Scanned
                            </span>
                          ) : (
                            <button
                              type="button"
                              disabled={isScanning}
                              onClick={() => handleDeepScanPivot(p.value)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-500/25 hover:bg-indigo-500/40 text-indigo-200 text-[10px] font-semibold transition-colors disabled:opacity-50"
                            >
                              {isScanning ? (
                                <><Loader variant="scramble" size={14} labels={{ scramble: "WAIT" }} className="text-indigo-200" /> Scanning</>
                              ) : (
                                "Deep Scan"
                              )}
                            </button>
                          )
                        )}
                        {isClickable && (
                          <button
                            type="button"
                            onClick={() => handlePivotSearch(p.value, p.pivot_type)}
                            title="Open in new search"
                            className="p-0.5 rounded hover:bg-white/10 transition-colors"
                          >
                            <ExternalLink className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    );
                  })}
                </CardContent>
              </Card>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* SOCIAL PROFILES (VERIFIED & LIKELY WAVE 2/3 ENRICHMENT)              */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {confidentSocials.length > 0 && (
            <section className="space-y-4">
              <SectionHeader
                icon={<Sparkles className="w-5 h-5 text-cyan-400" />}
                title="Verified & Likely Social Profiles"
                count={confidentSocials.length}
                countColor="bg-cyan-500/15 text-cyan-300"
              />
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {confidentSocials.map((sp: any) => (
                  <Card key={`${sp.platform}-${sp.url}`} className="border-white/5 bg-white/[0.03] hover:border-cyan-500/30 transition-colors">
                    <CardContent className="p-5 space-y-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          {sp.avatar_url ? (
                            <img
                              src={sp.avatar_url}
                              alt={sp.username}
                              referrerPolicy="no-referrer"
                              className="w-10 h-10 rounded-full object-cover border border-white/10 shrink-0"
                            />
                          ) : (
                            <div className="w-10 h-10 rounded-full bg-white/5 flex items-center justify-center text-cyan-400 shrink-0">
                              {getPlatformIcon(sp.platform)}
                            </div>
                          )}
                          <div className="min-w-0">
                            <p className="font-semibold text-sm truncate">{sp.display_name || sp.username}</p>
                            <p className="text-xs font-mono text-muted-foreground truncate">
                              {sp.platform} • @{sp.username}
                            </p>
                          </div>
                        </div>
                        <div className="flex flex-col items-end gap-1 shrink-0">
                          <Badge
                            variant="outline"
                            className={`text-[10px] ${sp.bucket === "verified" || sp.confidence === "high"
                              ? "border-emerald-500/30 text-emerald-300 bg-emerald-500/10"
                              : "border-amber-500/30 text-amber-300 bg-amber-500/10"
                              }`}
                          >
                            {sp.bucket ? `${sp.bucket} ${Math.round((sp.confidence_score ?? 0) * 100)}%` : sp.confidence}
                          </Badge>
                          <span className="text-[9px] text-muted-foreground uppercase tracking-wider">
                            {sp.source === "maigret" ? "Maigret" : "Verified API"}
                          </span>
                        </div>
                      </div>
                      {sp.bio && (
                        <p className="text-xs text-muted-foreground line-clamp-2">{sp.bio}</p>
                      )}
                      {sp.match_reasons?.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {sp.match_reasons.slice(0, 2).map((reason: string) => (
                            <span key={reason} className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-300/90 border border-emerald-500/15 truncate max-w-[220px]">
                              {reason}
                            </span>
                          ))}
                        </div>
                      )}
                      {sp.extracted_fields && Object.keys(sp.extracted_fields).length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {Object.entries(sp.extracted_fields).slice(0, 3).map(([k, v]) => (
                            <span key={k} className="text-[10px] px-1.5 py-0.5 rounded bg-white/5 text-muted-foreground truncate max-w-[160px]">
                              {k}: {String(v)}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
                        <span>
                          {sp.followers != null ? `${sp.followers.toLocaleString()} followers` : sp.location || ""}
                        </span>
                        <a
                          href={sp.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-cyan-400 hover:underline font-medium"
                        >
                          View <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* PGP & KEYBASE CRYPTOGRAPHIC VERIFICATION                             */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {(pgp?.found || keybase?.found) && (
            <section className="space-y-4">
              <SectionHeader
                icon={<KeyRound className="w-5 h-5 text-emerald-400" />}
                title="Cryptographic Identity (PGP & Keybase)"
              />
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {pgp?.found && (
                  <Card className="border-white/5 bg-white/[0.03]">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm font-semibold flex items-center justify-between">
                        <span>OpenPGP Keyserver</span>
                        {pgp.key_url && (
                          <a href={pgp.key_url} target="_blank" rel="noopener noreferrer" className="text-xs text-emerald-400 hover:underline inline-flex items-center gap-1">
                            Key <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs">
                      {pgp.fingerprint && (
                        <p className="font-mono text-muted-foreground truncate">FP: {pgp.fingerprint}</p>
                      )}
                      {pgp.uids?.map((uid: string) => (
                        <p key={uid} className="font-mono text-slate-200 bg-white/[0.03] px-2.5 py-1 rounded border border-white/5">
                          {uid}
                        </p>
                      ))}
                    </CardContent>
                  </Card>
                )}
                {keybase?.found && (
                  <Card className="border-white/5 bg-white/[0.03]">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm font-semibold flex items-center justify-between">
                        <span>Keybase (@{keybase.username})</span>
                        {keybase.profile_url && (
                          <a href={keybase.profile_url} target="_blank" rel="noopener noreferrer" className="text-xs text-emerald-400 hover:underline inline-flex items-center gap-1">
                            Profile <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs">
                      {keybase.full_name && <p className="font-semibold text-sm">{keybase.full_name}</p>}
                      {keybase.bio && <p className="text-muted-foreground">{keybase.bio}</p>}
                      {keybase.proofs?.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {keybase.proofs.map((pr: any, i: number) => (
                            <a
                              key={`${pr.proof_type}-${pr.nametag}-${i}`}
                              href={pr.service_url || keybase.profile_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 hover:brightness-125"
                            >
                              <CheckCircle2 className="w-3 h-3" />
                              {pr.proof_type}: {pr.nametag}
                            </a>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                )}
              </div>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* WEB MENTIONS & LINKEDIN DORKS                                        */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {dorks.length > 0 && (
            <section className="space-y-4">
              <SectionHeader
                icon={<Search className="w-5 h-5 text-blue-400" />}
                title="Web Mentions & LinkedIn"
                count={dorks.length}
                countColor="bg-blue-500/15 text-blue-300"
              />
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {dorks.map((d: any, idx: number) => {
                  const isLinkedIn = d.source === "linkedin" || String(d.url || "").includes("linkedin.com");
                  return (
                    <Card
                      key={`${d.url}-${idx}`}
                      className={`border-white/5 bg-white/[0.03] ${isLinkedIn ? "border-blue-500/30 bg-blue-500/[0.04]" : ""}`}
                    >
                      <CardContent className="p-4 space-y-2">
                        <div className="flex items-start justify-between gap-2">
                          <a
                            href={d.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="font-semibold text-sm text-blue-300 hover:underline line-clamp-1"
                          >
                            {d.title}
                          </a>
                          <Badge
                            variant="outline"
                            className={`text-[10px] shrink-0 ${isLinkedIn
                              ? "border-blue-500/40 bg-blue-500/15 text-blue-300"
                              : "border-white/10 text-muted-foreground"
                              }`}
                          >
                            {isLinkedIn ? "LinkedIn" : d.source || "web"}
                          </Badge>
                        </div>
                        {d.snippet && (
                          <p className="text-xs text-muted-foreground line-clamp-2">{d.snippet}</p>
                        )}
                        <p className="text-[11px] font-mono text-muted-foreground/70 truncate">{d.url}</p>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* PROFESSIONAL & LINKEDIN PROFILE                                      */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {professional && (
            <section className="space-y-4">
              <SectionHeader
                icon={<Briefcase className="w-5 h-5 text-sky-400" />}
                title="Professional & LinkedIn Profile"
              />
              <Card className="border-sky-500/20 bg-sky-500/[0.03]">
                <CardContent className="p-6 space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-xl font-bold">{professional.full_name || displayTarget}</h3>
                        <Badge variant="outline" className="text-[10px] border-sky-500/30 bg-sky-500/10 text-sky-300 uppercase">
                          {professional.provider}
                        </Badge>
                        <Badge
                          variant="outline"
                          className={`text-[10px] ${professional.confidence === "high"
                            ? "border-emerald-500/30 text-emerald-300 bg-emerald-500/10"
                            : professional.confidence === "medium"
                              ? "border-amber-500/30 text-amber-300 bg-amber-500/10"
                              : "border-white/10 text-muted-foreground"
                            }`}
                        >
                          {professional.confidence}
                        </Badge>
                      </div>
                      {professional.headline && (
                        <p className="text-sm text-slate-200">{professional.headline}</p>
                      )}
                      <div className="flex flex-wrap gap-3 text-xs text-muted-foreground pt-1">
                        {(professional.current_role || professional.current_company) && (
                          <span className="inline-flex items-center gap-1">
                            <Building2 className="w-3.5 h-3.5 text-sky-400" />
                            {[professional.current_role, professional.current_company].filter(Boolean).join(" @ ")}
                            {professional.current_company_domain && (
                              <span className="font-mono text-sky-300/80">({professional.current_company_domain})</span>
                            )}
                          </span>
                        )}
                        {professional.location && (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="w-3.5 h-3.5 text-sky-400" />
                            {professional.location}
                          </span>
                        )}
                      </div>
                    </div>
                    {professional.linkedin_url && (
                      <a
                        href={professional.linkedin_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={buttonVariants({ variant: "outline", size: "sm", className: "gap-1.5 border-sky-500/30 text-sky-300 hover:bg-sky-500/10 shrink-0" })}
                      >
                        LinkedIn Profile <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    )}
                  </div>

                  {professional.summary && (
                    <p className="text-xs text-muted-foreground leading-relaxed border-l-2 border-sky-500/30 pl-3">
                      {professional.summary}
                    </p>
                  )}

                  {professional.work_history?.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Work History</p>
                      <div className="space-y-2 border-l border-white/10 pl-4">
                        {professional.work_history.map((w: any, i: number) => (
                          <div key={`${w.company}-${i}`} className="text-xs space-y-0.5">
                            <p className="font-semibold text-slate-200">
                              {w.role ? `${w.role} — ` : ""}{w.company}
                            </p>
                            {w.date_range && <p className="text-muted-foreground font-mono text-[11px]">{w.date_range}</p>}
                            {w.description && <p className="text-muted-foreground line-clamp-2">{w.description}</p>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {professional.education?.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Education</p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {professional.education.map((edu: any, i: number) => (
                          <div key={`${edu.school}-${i}`} className="flex items-start gap-2 text-xs bg-white/[0.03] p-2.5 rounded-lg border border-white/5">
                            <GraduationCap className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
                            <div>
                              <p className="font-semibold text-slate-200">{edu.school}</p>
                              {(edu.degree || edu.field_of_study) && (
                                <p className="text-muted-foreground">{[edu.degree, edu.field_of_study].filter(Boolean).join(" in ")}</p>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {professional.skills?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {professional.skills.slice(0, 12).map((sk: string) => (
                        <span key={sk} className="text-[11px] px-2 py-0.5 rounded-full bg-white/5 border border-white/10 text-muted-foreground">
                          {sk}
                        </span>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </section>
          )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* PUBLIC RECORDS & WEB ARCHIVES                                        */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {public_records && (
            public_records.wayback?.length > 0 ||
            public_records.academic_profiles?.length > 0 ||
            public_records.corporate_records?.length > 0 ||
            public_records.sec_filings?.length > 0 ||
            public_records.notices?.length > 0
          ) && (
              <section className="space-y-4">
                <SectionHeader
                  icon={<Archive className="w-5 h-5 text-amber-400" />}
                  title="Public Records & Web Archives"
                />
                <div className="space-y-4">
                  {public_records.wayback?.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {public_records.wayback.map((wb: any) => (
                        <Card key={wb.target_url} className="border-white/5 bg-white/[0.03]">
                          <CardHeader className="pb-2">
                            <CardTitle className="text-sm font-semibold flex items-center justify-between gap-2">
                              <span className="truncate font-mono">{wb.target_url}</span>
                              <Badge variant="outline" className="text-[10px] border-amber-500/30 bg-amber-500/10 text-amber-300 shrink-0">
                                {wb.snapshot_count} snapshots
                              </Badge>
                            </CardTitle>
                          </CardHeader>
                          <CardContent className="space-y-2.5 text-xs">
                            <p className="text-muted-foreground font-mono">
                              Captured: {wb.first_capture} → {wb.last_capture}
                            </p>
                            {wb.notable_urls?.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {wb.notable_urls.map((snap: any) => (
                                  <a
                                    key={snap.archive_url}
                                    href={snap.archive_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/20 text-amber-200 hover:brightness-125"
                                  >
                                    <FileText className="w-3 h-3" />
                                    {snap.category || "archive"} ({snap.timestamp})
                                  </a>
                                ))}
                              </div>
                            )}
                          </CardContent>
                        </Card>
                      ))}
                    </div>
                  )}

                  {public_records.academic_profiles?.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {public_records.academic_profiles.map((ap: any) => (
                        <Card key={ap.openalex_id} className="border-white/5 bg-white/[0.03]">
                          <CardHeader className="pb-2">
                            <CardTitle className="text-sm font-semibold flex items-center justify-between gap-2">
                              <span className="flex items-center gap-2">
                                <BookOpen className="w-4 h-4 text-emerald-400" />
                                {ap.display_name}
                              </span>
                              <a href={ap.profile_url} target="_blank" rel="noopener noreferrer" className="text-xs text-emerald-400 hover:underline inline-flex items-center gap-1">
                                OpenAlex <ExternalLink className="w-3 h-3" />
                              </a>
                            </CardTitle>
                          </CardHeader>
                          <CardContent className="space-y-3 text-xs">
                            <div className="flex flex-wrap gap-2">
                              <Badge variant="outline" className="text-[10px] border-emerald-500/30 text-emerald-300 bg-emerald-500/10">
                                {ap.works_count} works
                              </Badge>
                              <Badge variant="outline" className="text-[10px] border-white/10">
                                {ap.cited_by_count.toLocaleString()} citations
                              </Badge>
                              {ap.h_index != null && (
                                <Badge variant="outline" className="text-[10px] border-white/10">
                                  h-index {ap.h_index}
                                </Badge>
                              )}
                            </div>
                            {ap.affiliations?.length > 0 && (
                              <p className="text-muted-foreground">{ap.affiliations.join(" · ")}</p>
                            )}
                            {ap.top_works?.length > 0 && (
                              <div className="space-y-1.5 pt-1">
                                {ap.top_works.slice(0, 3).map((w: any, idx: number) => (
                                  <div key={`${w.title}-${idx}`} className="flex items-start justify-between gap-2 bg-white/[0.02] p-2 rounded border border-white/5">
                                    <a
                                      href={w.url || ap.profile_url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="text-slate-200 hover:underline line-clamp-1"
                                    >
                                      {w.title}
                                    </a>
                                    <span className="text-muted-foreground font-mono shrink-0">
                                      {w.publication_year || ""}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </CardContent>
                        </Card>
                      ))}
                    </div>
                  )}

                  {(public_records.corporate_records?.length > 0 || public_records.sec_filings?.length > 0) && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {public_records.corporate_records?.length > 0 && (
                        <Card className="border-white/5 bg-white/[0.03]">
                          <CardHeader className="pb-2">
                            <CardTitle className="text-sm font-semibold">Corporate Directorships (OpenCorporates)</CardTitle>
                          </CardHeader>
                          <CardContent className="space-y-2 text-xs">
                            {public_records.corporate_records.map((cr: any, i: number) => (
                              <div key={`${cr.company_name}-${i}`} className="flex items-center justify-between gap-2 p-2 rounded bg-white/[0.02] border border-white/5">
                                <div className="min-w-0">
                                  <p className="font-semibold text-slate-200 truncate">{cr.company_name}</p>
                                  <p className="text-muted-foreground">
                                    {[cr.position, cr.jurisdiction_code?.toUpperCase()].filter(Boolean).join(" · ")}
                                  </p>
                                </div>
                                {cr.source_url && (
                                  <a href={cr.source_url} target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:underline shrink-0">
                                    <ExternalLink className="w-3.5 h-3.5" />
                                  </a>
                                )}
                              </div>
                            ))}
                          </CardContent>
                        </Card>
                      )}

                      {public_records.sec_filings?.length > 0 && (
                        <Card className="border-white/5 bg-white/[0.03]">
                          <CardHeader className="pb-2">
                            <CardTitle className="text-sm font-semibold">SEC EDGAR Filings</CardTitle>
                          </CardHeader>
                          <CardContent className="space-y-2 text-xs">
                            {public_records.sec_filings.map((sf: any, i: number) => (
                              <div key={`${sf.accession_number || sf.entity_name}-${i}`} className="flex items-center justify-between gap-2 p-2 rounded bg-white/[0.02] border border-white/5">
                                <div className="min-w-0">
                                  <div className="flex items-center gap-2">
                                    <Badge variant="outline" className="text-[10px] border-amber-500/30 text-amber-300">
                                      {sf.form_type}
                                    </Badge>
                                    <span className="font-semibold text-slate-200 truncate">{sf.entity_name}</span>
                                  </div>
                                  {sf.filed_date && <p className="text-muted-foreground font-mono mt-0.5">{sf.filed_date}</p>}
                                </div>
                                {sf.filing_url && (
                                  <a href={sf.filing_url} target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:underline shrink-0">
                                    <ExternalLink className="w-3.5 h-3.5" />
                                  </a>
                                )}
                              </div>
                            ))}
                          </CardContent>
                        </Card>
                      )}
                    </div>
                  )}

                  {public_records.notices?.length > 0 && (
                    <div className="text-xs text-muted-foreground/80 flex flex-wrap gap-2">
                      {public_records.notices.map((n: string) => (
                        <span key={n} className="px-2.5 py-1 rounded bg-white/[0.03] border border-white/5">
                          {n}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </section>
            )}

          {/* ═══════════════════════════════════════════════════════════════════ */}
          {/* DOMAIN INTELLIGENCE                                                  */}
          {/* ═══════════════════════════════════════════════════════════════════ */}
          {domain && (
            <section className="space-y-4">
              <SectionHeader icon={<Server className="w-5 h-5 text-cyan-400" />} title="Domain Intelligence" />
              <Card className="border-white/5 bg-white/[0.03]">
                <CardContent className="p-6">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                    {/* Left: WHOIS */}
                    <div className="space-y-3">
                      <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest">WHOIS</p>
                      <div className="space-y-2 text-sm">
                        <DomainRow label="Domain" value={domain.domain} mono />
                        <DomainRow label="Registrar" value={domain.registrar} />
                        <DomainRow label="Created" value={domain.creation_date?.slice(0, 10)} />
                        <DomainRow label="Expires" value={domain.expiration_date?.slice(0, 10)} />
                        {domain.nameservers?.length > 0 && (
                          <DomainRow label="Nameservers" value={domain.nameservers.join(", ")} mono />
                        )}
                      </div>
                    </div>
                    {/* Right: Email security */}
                    <div className="space-y-3">
                      <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest">Email Security</p>
                      <div className="space-y-2 text-sm">
                        {domain.organization && <DomainRow label="Organization" value={domain.organization} />}
                        {domain.email_pattern && <DomainRow label="Email Pattern" value={domain.email_pattern} mono />}
                        <SecurityRow label="SPF" value={domain.spf_record} />
                        <SecurityRow label="DMARC" value={domain.dmarc_record} />
                        {domain.mx_records?.length > 0 && (
                          <div>
                            <p className="text-xs text-muted-foreground mb-1">MX Records</p>
                            {domain.mx_records.map((mx: string) => (
                              <p key={mx} className="text-xs font-mono text-cyan-300/80 truncate">{mx}</p>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {domain.contacts?.length > 0 && (
                    <div className="mt-6 pt-5 border-t border-white/10 space-y-3">
                      <p className="text-xs font-semibold text-muted-foreground uppercase tracking-widest">
                        Discovered Domain Contacts ({domain.contacts.length})
                      </p>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
                        {domain.contacts.map((ct: any) => (
                          <div key={ct.email} className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-white/[0.02] border border-white/5">
                            <div className="min-w-0">
                              <p className="font-mono font-semibold text-slate-200 truncate">{ct.email}</p>
                              <p className="text-muted-foreground truncate">
                                {[ct.first_name, ct.last_name].filter(Boolean).join(" ") || "Contact"}
                                {ct.position ? ` · ${ct.position}` : ""}
                              </p>
                            </div>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => handlePivotSearch(ct.email, "email")}
                              className="h-7 px-2.5 text-[11px] shrink-0"
                            >
                              Pivot Scan
                            </Button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            </section>
          )}

          {/* ─── Close Tab 1 & Render Tab 2 / Tab 3 ────────────────────────── */}
        </>
      )}

      {activeTab === "graph" && (
        <section className="space-y-4">
          <SectionHeader icon={<Network className="w-5 h-5 text-indigo-400" />} title="Identity Correlation Graph" />
          <IdentityGraph graph={identity_graph} searchId={searchId} enablePivot={true} />
        </section>
      )}

      {activeTab === "timeline" && (
        <section className="space-y-4">
          <SectionHeader icon={<Clock className="w-5 h-5 text-indigo-400" />} title="Chronological Timeline" />
          <TimelineView searchId={searchId} />
        </section>
      )}

      {activeTab === "geo" && (
        <section className="space-y-4">
          <SectionHeader icon={<MapPin className="w-5 h-5 text-indigo-400" />} title="Geographic & Infrastructure Map" />
          <GeoInfraMap searchId={searchId} />
        </section>
      )}

      <AttachSearchModal
        open={addToCaseOpen}
        mode="add-search-to-existing-case"
        searchId={searchId}
        onClose={() => setAddToCaseOpen(false)}
      />
      <ShareLinkDialog
        open={shareOpen}
        resourceType="search"
        resourceId={searchId}
        onClose={() => setShareOpen(false)}
      />
      <ReportBuilderModal
        open={reportBuilderOpen}
        resourceType="search"
        resourceId={searchId}
        onClose={() => setReportBuilderOpen(false)}
      />

      {activeTab === "evidence" && (
        <div className="space-y-8">
          <section className="space-y-4">
            <SectionHeader
              icon={<FileWarning className="w-5 h-5 text-amber-400" />}
              title="Possible / Unverified Matches (<40%)"
              count={possibleSocials.length}
              countColor="bg-amber-500/15 text-amber-300"
            />
            {possibleSocials.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {possibleSocials.map((sp: any) => (
                  <Card key={`${sp.platform}-${sp.url}`} className="border-white/5 bg-white/[0.02] opacity-85">
                    <CardContent className="p-4 space-y-2.5 text-xs">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-semibold text-sm truncate">{sp.display_name || sp.username}</p>
                          <p className="font-mono text-muted-foreground truncate">{sp.platform} • @{sp.username}</p>
                        </div>
                        <Badge variant="outline" className="text-[10px] border-white/10 text-muted-foreground shrink-0">
                          {Math.round((sp.confidence_score ?? 0) * 100)}%
                        </Badge>
                      </div>
                      {sp.match_reasons?.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {sp.match_reasons.map((r: string) => (
                            <span key={r} className="text-[10px] px-1.5 py-0.5 rounded bg-white/5 text-muted-foreground border border-white/5">
                              {r}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="flex justify-end">
                        <a href={sp.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-cyan-400 hover:underline">
                          Inspect <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            ) : (
              <Card className="border-white/5 bg-white/[0.02]">
                <CardContent className="p-5 text-xs text-muted-foreground">
                  No low-confidence matches were filtered out for this search.
                </CardContent>
              </Card>
            )}
          </section>

          <section className="space-y-4">
            <SectionHeader
              icon={<Server className="w-5 h-5 text-cyan-400" />}
              title="Module Execution Telemetry"
              count={module_statuses.length}
            />
            {module_statuses.length > 0 ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {module_statuses.map((ms: any, idx: number) => {
                  const stateColors: Record<string, string> = {
                    ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
                    partial: "bg-amber-500/15 text-amber-300 border-amber-500/30",
                    rate_limited: "bg-orange-500/15 text-orange-300 border-orange-500/30",
                    timeout: "bg-red-500/15 text-red-300 border-red-500/30",
                    error: "bg-red-500/15 text-red-300 border-red-500/30",
                    skipped: "bg-white/10 text-muted-foreground border-white/10",
                  };
                  return (
                    <Card key={`${ms.module}-${ms.wave}-${idx}`} className="border-white/5 bg-white/[0.02]">
                      <CardContent className="p-3.5 space-y-1.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold truncate">{ms.module}</span>
                          <Badge className={`text-[10px] border ${stateColors[ms.state] || stateColors.skipped}`}>
                            {ms.state}
                          </Badge>
                        </div>
                        <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                          <span>Wave {ms.wave} • {ms.items_found ?? 0} items</span>
                          <span>{ms.duration_ms ?? 0}ms</span>
                        </div>
                        {ms.detail && (
                          <p className="text-[10px] text-muted-foreground/80 truncate" title={ms.detail}>
                            {ms.detail}
                          </p>
                        )}
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            ) : (
              <Card className="border-white/5 bg-white/[0.02]">
                <CardContent className="p-5 text-xs text-muted-foreground">
                  No module telemetry recorded for this scan.
                </CardContent>
              </Card>
            )}
          </section>

          <section className="space-y-4">
            <SectionHeader
              icon={<AlertCircle className="w-5 h-5 text-slate-400" />}
              title="Module Audit & Error Log"
              count={errorEntries.length}
            />
            {errorEntries.length > 0 ? (
              <Card className="border-white/5 bg-white/[0.02]">
                <CardContent className="p-4 space-y-2 text-xs">
                  {errorEntries.map(([mod, msg]) => (
                    <div key={mod} className="flex items-start justify-between gap-3 p-2 rounded bg-red-500/5 border border-red-500/15">
                      <span className="font-mono font-semibold text-red-300 shrink-0">{mod}</span>
                      <span className="text-muted-foreground break-all">{String(msg)}</span>
                    </div>
                  ))}
                </CardContent>
              </Card>
            ) : (
              <Card className="border-white/5 bg-white/[0.02]">
                <CardContent className="p-5 text-xs text-muted-foreground">
                  All executed OSINT modules completed without errors.
                </CardContent>
              </Card>
            )}
          </section>
        </div>
      )}

      {/* ─── Ethical Disclaimer ─────────────────────────────────────────── */}
      <footer className="border-t border-white/5 pt-8 pb-4 text-center space-y-2">
        <div className="flex items-center justify-center gap-2 text-amber-500/70">
          <AlertTriangle className="w-4 h-4" />
          <p className="text-xs font-semibold uppercase tracking-wider">Ethical Use Only</p>
        </div>
        <p className="text-xs text-muted-foreground/60 max-w-xl mx-auto leading-relaxed">
          NexusProbe collects only publicly available data. Users are responsible for compliance with applicable laws.
          This tool must not be used for stalking, harassment, or any unlawful surveillance activity.
        </p>
      </footer>
    </div>
  );
}

// ─── Sub-components ───────────────────────────────────────────────────────────

function SectionHeader({ icon, title, count, countColor }: {
  icon: React.ReactNode; title: string; count?: number; countColor?: string;
}) {
  return (
    <div className="flex items-center gap-3">
      <div className="text-muted-foreground">{icon}</div>
      <h2 className="text-lg font-bold tracking-tight">{title}</h2>
      {count != null && (
        <span className={`text-xs px-2 py-0.5 rounded-full font-semibold ${countColor ?? "bg-white/10 text-muted-foreground"}`}>
          {count}
        </span>
      )}
    </div>
  );
}

function StatPill({ icon, label, value, color, bg }: {
  icon: React.ReactNode; label: string; value: number | string; color: string; bg: string;
}) {
  return (
    <div className={`flex items-center gap-2.5 px-4 py-2.5 rounded-xl ${bg} border border-white/5`}>
      <div className={color}>{icon}</div>
      <div>
        <p className={`text-lg font-black leading-none ${color}`}>{value}</p>
        <p className="text-[10px] text-muted-foreground mt-0.5">{label}</p>
      </div>
    </div>
  );
}

function MiniStat({ icon, label, value }: { icon: React.ReactNode; label: string; value: any }) {
  return (
    <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <span className="shrink-0">{icon}</span>
      <span className="truncate" title={String(value)}>{String(value)}</span>
    </div>
  );
}

function DomainRow({ label, value, mono }: { label: string; value?: string | null; mono?: boolean }) {
  if (!value) return null;
  return (
    <div className="flex items-start justify-between gap-2">
      <span className="text-muted-foreground shrink-0">{label}</span>
      <span className={`text-right truncate max-w-[60%] ${mono ? "font-mono text-xs text-cyan-300/80" : ""}`}>{value}</span>
    </div>
  );
}

function SecurityRow({ label, value }: { label: string; value?: string | null }) {
  const present = Boolean(value);
  return (
    <div className="flex items-center gap-2">
      {present
        ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
        : <ShieldAlert className="w-3.5 h-3.5 text-red-400 shrink-0" />}
      <span className="text-muted-foreground">{label}</span>
      <span className={`ml-auto text-xs ${present ? "text-emerald-400" : "text-red-400"}`}>
        {present ? "Configured" : "Missing"}
      </span>
    </div>
  );
}
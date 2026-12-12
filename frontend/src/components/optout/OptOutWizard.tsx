"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import type { OptOutChallengeResponse } from "@/types/phaseC";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ShieldCheck, Mail, Globe, AtSign, CheckCircle2, Copy, RefreshCw } from "lucide-react";
import { toast } from "sonner";

type TargetType = "email" | "domain" | "username";

export default function OptOutWizard() {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [targetType, setTargetType] = useState<TargetType>("email");
  const [target, setTarget] = useState("");
  const [challenge, setChallenge] = useState<OptOutChallengeResponse | null>(null);
  const [code, setCode] = useState("");
  const [profileUrl, setProfileUrl] = useState("");
  const [status, setStatus] = useState<string>("pending");
  const [loading, setLoading] = useState(false);

  const methodForType =
    targetType === "email" ? "email_otp" : targetType === "domain" ? "dns_txt" : "profile_bio";

  const handleRequestChallenge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!target.trim()) {
      toast.error("Please enter an identifier.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/optout/request", {
        method: "POST",
        body: JSON.stringify({
          target: target.trim(),
          target_type: targetType,
          verification_method: methodForType,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Request failed");
      setChallenge(json);
      setStatus(json.status);
      setStep(2);
    } catch (err: any) {
      toast.error(err.message || "Could not create verification challenge.");
    } finally {
      setLoading(false);
    }
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!challenge) return;
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/optout/verify", {
        method: "POST",
        body: JSON.stringify({
          request_id: challenge.request_id,
          code: code.trim() || undefined,
          profile_url: profileUrl.trim() || undefined,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Verification failed");
      setStatus(json.status);
      setStep(3);
      toast.success("Ownership verified. Identifier suppressed.");
    } catch (err: any) {
      toast.error(err.message || "Verification did not match.");
    } finally {
      setLoading(false);
    }
  };

  const handleCheckStatus = async () => {
    if (!challenge) return;
    try {
      const res = await apiFetch(`/api/v1/optout/status?request_id=${encodeURIComponent(challenge.request_id)}`);
      const json = await res.json();
      if (res.ok) setStatus(json.status);
    } catch {
      // ignore
    }
  };

  return (
    <Card className="border-white/10 bg-white/[0.02]">
      <CardContent className="p-6 space-y-6">
        {/* Stepper */}
        <div className="flex items-center gap-2 text-xs">
          {[1, 2, 3].map((s) => (
            <div key={s} className="flex items-center gap-2">
              <span
                className={`w-6 h-6 rounded-full flex items-center justify-center font-bold border ${
                  step >= s
                    ? "bg-indigo-500/20 text-indigo-300 border-indigo-500/40"
                    : "bg-white/5 text-muted-foreground border-white/10"
                }`}
              >
                {s}
              </span>
              <span className={step === s ? "text-slate-100 font-semibold" : "text-muted-foreground"}>
                {s === 1 ? "Identifier" : s === 2 ? "Verify Ownership" : "Suppressed"}
              </span>
              {s < 3 && <span className="text-white/20 mx-1">→</span>}
            </div>
          ))}
        </div>

        {step === 1 && (
          <form onSubmit={handleRequestChallenge} className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {[
                { id: "email", label: "Email (OTP)", icon: Mail },
                { id: "domain", label: "Domain (DNS TXT)", icon: Globe },
                { id: "username", label: "Username (Profile Bio)", icon: AtSign },
              ].map((t) => {
                const Icon = t.icon;
                const active = targetType === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTargetType(t.id as TargetType)}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold border ${
                      active
                        ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                        : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    {t.label}
                  </button>
                );
              })}
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Identifier to Suppress
              </label>
              <Input
                value={target}
                onChange={(e) => setTarget(e.target.value)}
                placeholder={
                  targetType === "email"
                    ? "you@example.com"
                    : targetType === "domain"
                    ? "yourdomain.com"
                    : "your_username"
                }
                required
              />
            </div>

            <Button type="submit" disabled={loading} className="bg-indigo-600 hover:bg-indigo-500 text-white">
              {loading ? "Generating Challenge..." : "Continue to Verification"}
            </Button>
          </form>
        )}

        {step === 2 && challenge && (
          <form onSubmit={handleVerify} className="space-y-4">
            <div className="rounded-xl border border-indigo-500/20 bg-indigo-500/5 p-4 space-y-2 text-xs">
              <p className="font-semibold text-indigo-200">Verification Instructions</p>
              <p className="text-slate-300">{challenge.instructions}</p>
              {challenge.challenge_token && (
                <div className="flex items-center justify-between gap-2 rounded-lg bg-black/40 border border-white/10 px-3 py-2 font-mono text-[11px] text-emerald-300">
                  <span className="truncate">{challenge.challenge_token}</span>
                  <button
                    type="button"
                    onClick={() => {
                      navigator.clipboard.writeText(challenge.challenge_token || "");
                      toast.success("Token copied.");
                    }}
                    className="text-muted-foreground hover:text-white shrink-0"
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>

            {challenge.verification_method === "email_otp" && (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">6-Digit Verification Code</label>
                <Input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="123456"
                  maxLength={10}
                  required
                />
              </div>
            )}

            {challenge.verification_method === "profile_bio" && (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Public Profile URL (HTTPS)</label>
                <Input
                  value={profileUrl}
                  onChange={(e) => setProfileUrl(e.target.value)}
                  placeholder="https://github.com/yourhandle"
                  required
                />
              </div>
            )}

            <div className="flex items-center gap-2">
              <Button type="button" variant="ghost" onClick={() => setStep(1)}>
                Back
              </Button>
              <Button type="submit" disabled={loading} className="bg-indigo-600 hover:bg-indigo-500 text-white">
                {loading ? "Verifying..." : "Verify & Suppress"}
              </Button>
            </div>
          </form>
        )}

        {step === 3 && challenge && (
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <CheckCircle2 className="w-8 h-8 text-emerald-400 shrink-0" />
              <div>
                <h3 className="text-base font-bold text-slate-100">Opt-Out Confirmed</h3>
                <p className="text-xs text-muted-foreground">
                  Your identifier is stored exclusively as a keyed one-way cryptographic hash and suppressed from future scans.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-white/10 bg-white/[0.02] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
              <div>
                <span className="text-muted-foreground">Receipt ID: </span>
                <span className="font-mono text-slate-200">{challenge.request_id}</span>
              </div>
              <div className="flex items-center gap-2">
                <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30 border uppercase text-[10px]">
                  {status}
                </Badge>
                <Button variant="ghost" size="sm" onClick={handleCheckStatus}>
                  <RefreshCw className="w-3.5 h-3.5" />
                </Button>
              </div>
            </div>
          </div>
        )}

        <div className="pt-3 border-t border-white/10 flex items-center gap-2 text-[11px] text-muted-foreground">
          <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
          <span>
            Privacy guarantee: NexusProbe never stores plaintext opted-out identifiers and returns uniform non-oracle responses.
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

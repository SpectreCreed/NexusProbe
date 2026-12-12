import OptOutWizard from "@/components/optout/OptOutWizard";
import { ShieldOff } from "lucide-react";

export default function OptOutPage() {
  return (
    <div className="max-w-2xl mx-auto p-4 md:p-8 space-y-6">
      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs font-semibold">
          <ShieldOff className="w-3.5 h-3.5" />
          Privacy & Opt-Out Portal
        </div>
        <h1 className="text-2xl font-bold tracking-tight">Request Identifier Suppression</h1>
        <p className="text-sm text-muted-foreground">
          Verify ownership of an email address, domain, or username to permanently suppress it from NexusProbe lookups and pivot scans.
        </p>
      </div>

      <OptOutWizard />
    </div>
  );
}

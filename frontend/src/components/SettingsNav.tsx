"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Bell, Key, Plug } from "lucide-react";

const TABS = [
  { href: "/settings/alerts", label: "Alert Channels", icon: Bell },
  { href: "/settings/developer", label: "Developer API", icon: Key },
  { href: "/settings/integrations", label: "BYOK Integrations", icon: Plug },
];

export default function SettingsNav() {
  const pathname = usePathname();
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-white/10 pb-3">
      {TABS.map((t) => {
        const Icon = t.icon;
        const active = pathname.startsWith(t.href);
        return (
          <Link
            key={t.href}
            href={t.href}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold border transition-colors ${
              active
                ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {t.label}
          </Link>
        );
      })}
    </div>
  );
}

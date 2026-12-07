"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Search, History, Layers, Shield } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Investigate", icon: Search },
  { href: "/history", label: "History", icon: History },
  { href: "/bulk", label: "Bulk Scan", icon: Layers },
];

export default function Navbar() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-background/80 backdrop-blur-xl print:hidden">
      <div className="max-w-6xl mx-auto px-4 md:px-8 h-14 flex items-center justify-between gap-4">
        <Link href="/" className="flex items-center gap-2 font-bold tracking-tight text-slate-100">
          <div className="w-7 h-7 rounded-lg bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
            <Shield className="w-4 h-4" />
          </div>
          <span>NexusProbe</span>
        </Link>

        <nav className="flex items-center gap-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/"
                ? pathname === "/" || pathname.startsWith("/dashboard")
                : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors border ${
                  active
                    ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                    : "text-muted-foreground border-transparent hover:text-foreground hover:bg-white/[0.04]"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}

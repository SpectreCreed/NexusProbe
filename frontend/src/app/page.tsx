import SearchForm from "@/components/SearchForm";
import SpotlightCard from "@/components/SpotlightCard";
import DecryptedText from "@/components/DecryptedText";
import ShinyText from "@/components/ShinyText";
import Particles from "@/components/Particles";
import { Lock, Globe, Search, AlertTriangle, ShieldCheck, Zap } from "lucide-react";

export default function Home() {
  return (
    <main className="flex-1 flex flex-col items-center justify-start pt-12 md:pt-16 relative overflow-hidden">
      {/* Background Cyber Network Particles */}
      <div className="absolute inset-0 -z-10 h-[650px] w-full pointer-events-none opacity-40">
        <Particles
          particleCount={70}
          particleSpread={10}
          speed={0.12}
          particleColors={["#6366f1", "#06b6d4", "#3b82f6"]}
          particleBaseSize={90}
          sizeRandomness={0.75}
          cameraDistance={22}
          connections={true}
          connectionDistance={115}
          glow={0.5}
          twinkle={0.3}
          hoverEffect="parallax"
        />
      </div>

      {/* Hero Section */}
      <section className="relative flex flex-col items-center justify-center min-h-[50vh] text-center px-4 w-full max-w-5xl">
        {/* Ambient background glows */}
        <div className="absolute top-1/4 left-1/4 w-96 h-96 rounded-full bg-indigo-600/10 blur-[100px] pointer-events-none -z-10"></div>
        <div className="absolute top-1/4 right-1/4 w-96 h-96 rounded-full bg-cyan-600/10 blur-[100px] pointer-events-none -z-10"></div>

        {/* Shimmer Badge */}
        <div className="inline-flex items-center gap-2.5 px-4 py-2 rounded-full bg-indigo-950/60 border border-indigo-500/30 shadow-[0_0_20px_rgba(99,102,241,0.15)] mb-8 backdrop-blur-md">
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-indigo-400 opacity-75"></span>
            <span className="relative inline-flex rounded-full h-2 w-2 bg-indigo-400"></span>
          </span>
          <ShinyText
            text="Open Source Intelligence Platform"
            color="#a5b4fc"
            shineColor="#ffffff"
            speed={2.5}
            glow={0.2}
            className="text-xs md:text-sm font-semibold tracking-wide uppercase"
          />
        </div>

        {/* Headline with Decrypted Text */}
        <h1 className="text-5xl sm:text-6xl md:text-7xl font-black leading-[1.1] tracking-tight mb-6">
          <span className="text-slate-100 block">Uncover</span>
          <DecryptedText
            text="Digital Footprints"
            animateOn="view"
            revealDirection="center"
            speed={40}
            maxIterations={14}
            sequential={true}
            className="bg-clip-text text-transparent bg-gradient-to-r from-indigo-400 via-cyan-400 to-sky-300 font-black"
            encryptedClassName="text-cyan-400/80 font-mono font-black"
          />
        </h1>

        <p className="text-slate-400 text-lg md:text-xl max-w-2xl mx-auto mb-10 leading-relaxed font-normal">
          Transform any email address into an actionable intelligence profile.
          Instantly detect breaches, active web footprint, domain architecture, and risk exposure.
        </p>

        {/* Search Box */}
        <div className="w-full max-w-2xl mx-auto">
          <SearchForm />
          <div className="flex items-center justify-center gap-2 mt-4 text-xs text-slate-500">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            <span>Non-intrusive OSINT queries &bull; Strictly ethical intelligence collection</span>
          </div>
        </div>
      </section>

      {/* Feature Cards with SpotlightCard */}
      <section className="max-w-6xl w-full mx-auto px-4 py-20">
        <div className="text-center mb-10">
          <h2 className="text-xs uppercase tracking-widest text-indigo-400 font-semibold mb-2">Capabilities</h2>
          <p className="text-2xl md:text-3xl font-bold text-slate-100">Multi-Vector Target Analysis</p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          <SpotlightCard
            spotlightColor="rgba(239, 68, 68, 0.25)"
            intensity={0.4}
            spotlightSize={260}
            className="border border-white/10 bg-slate-950/70 p-6 rounded-2xl backdrop-blur-xl group hover:border-red-500/40 transition-colors"
          >
            <div className="w-12 h-12 rounded-xl bg-red-500/10 border border-red-500/20 flex items-center justify-center mb-5 text-red-400 group-hover:scale-105 group-hover:bg-red-500/20 transition-all">
              <Lock className="w-6 h-6" />
            </div>
            <h3 className="font-semibold text-lg text-slate-100 mb-2">Data Breaches</h3>
            <p className="text-slate-400 text-sm leading-relaxed">
              XposedOrNot integration to surface known breach exposures with dates, source leaks, and data types.
            </p>
          </SpotlightCard>

          <SpotlightCard
            spotlightColor="rgba(99, 102, 241, 0.25)"
            intensity={0.4}
            spotlightSize={260}
            className="border border-white/10 bg-slate-950/70 p-6 rounded-2xl backdrop-blur-xl group hover:border-indigo-500/40 transition-colors"
          >
            <div className="w-12 h-12 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center mb-5 text-indigo-400 group-hover:scale-105 group-hover:bg-indigo-500/20 transition-all">
              <Globe className="w-6 h-6" />
            </div>
            <h3 className="font-semibold text-lg text-slate-100 mb-2">Registered Accounts</h3>
            <p className="text-slate-400 text-sm leading-relaxed">
              Holehe checks 100+ web services to identify active social and SaaS account registrations.
            </p>
          </SpotlightCard>

          <SpotlightCard
            spotlightColor="rgba(6, 182, 212, 0.25)"
            intensity={0.4}
            spotlightSize={260}
            className="border border-white/10 bg-slate-950/70 p-6 rounded-2xl backdrop-blur-xl group hover:border-cyan-500/40 transition-colors"
          >
            <div className="w-12 h-12 rounded-xl bg-cyan-500/10 border border-cyan-500/20 flex items-center justify-center mb-5 text-cyan-400 group-hover:scale-105 group-hover:bg-cyan-500/20 transition-all">
              <Search className="w-6 h-6" />
            </div>
            <h3 className="font-semibold text-lg text-slate-100 mb-2">Domain Intelligence</h3>
            <p className="text-slate-400 text-sm leading-relaxed">
              WHOIS registration data, authoritative MX records, SPF, and DMARC email security analysis.
            </p>
          </SpotlightCard>

          <SpotlightCard
            spotlightColor="rgba(245, 158, 11, 0.25)"
            intensity={0.4}
            spotlightSize={260}
            className="border border-white/10 bg-slate-950/70 p-6 rounded-2xl backdrop-blur-xl group hover:border-amber-500/40 transition-colors"
          >
            <div className="w-12 h-12 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center mb-5 text-amber-400 group-hover:scale-105 group-hover:bg-amber-500/20 transition-all">
              <AlertTriangle className="w-6 h-6" />
            </div>
            <h3 className="font-semibold text-lg text-slate-100 mb-2">Risk Scoring</h3>
            <p className="text-slate-400 text-sm leading-relaxed">
              Automated 0–100 exposure score calculated dynamically based on breaches and digital footprint.
            </p>
          </SpotlightCard>
        </div>
      </section>
    </main>
  );
}

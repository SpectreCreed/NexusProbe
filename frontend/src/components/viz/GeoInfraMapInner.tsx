"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { apiFetch } from "@/lib/api";
import type { GeoArc, GeoPoint } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import WorldMapSvgFallback from "@/components/viz/WorldMapSvgFallback";
import { MapPin, Globe } from "lucide-react";

const CATEGORY_COLORS: Record<string, string> = {
  ip_infra: "#06b6d4",
  domain_registrant: "#8b5cf6",
  profile_location: "#10b981",
  phone_region: "#f59e0b",
  corporate_hq: "#6366f1",
  other: "#94a3b8",
};

export default function GeoInfraMapInner({
  searchId,
  caseId,
}: {
  searchId?: string;
  caseId?: string;
}) {
  const [points, setPoints] = useState<GeoPoint[]>([]);
  const [arcs, setArcs] = useState<GeoArc[]>([]);
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState<string>("all");
  const [selected, setSelected] = useState<GeoPoint | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  useEffect(() => {
    const endpoint = caseId
      ? `/api/v1/cases/${caseId}/geo`
      : searchId
      ? `/api/v1/search/${searchId}/geo`
      : null;
    if (!endpoint) return;

    let active = true;
    setLoading(true);
    (async () => {
      try {
        const res = await apiFetch(endpoint);
        if (!res.ok) return;
        const json = await res.json();
        if (active) {
          setPoints(json.points || []);
          setArcs(json.arcs || []);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [searchId, caseId]);

  const filteredPoints = useMemo(() => {
    if (category === "all") return points;
    return points.filter((p) => p.category === category);
  }, [points, category]);

  useEffect(() => {
    if (loading || webglFailed || !mapContainerRef.current || filteredPoints.length === 0) {
      return;
    }
    try {
      const map = new maplibregl.Map({
        container: mapContainerRef.current,
        style: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        center: [filteredPoints[0].longitude, filteredPoints[0].latitude],
        zoom: filteredPoints.length === 1 ? 4 : 1.5,
      });
      mapRef.current = map;

      const markers: maplibregl.Marker[] = [];
      map.on("load", () => {
        for (const pt of filteredPoints) {
          const el = document.createElement("div");
          el.className = "w-3.5 h-3.5 rounded-full border-2 border-white cursor-pointer shadow-lg";
          el.style.backgroundColor = CATEGORY_COLORS[pt.category] || "#6366f1";
          el.title = pt.label;
          el.addEventListener("click", () => setSelected(pt));
          const marker = new maplibregl.Marker({ element: el })
            .setLngLat([pt.longitude, pt.latitude])
            .addTo(map);
          markers.push(marker);
        }
      });

      map.on("error", () => {
        // Tile/WebGL error fallback
      });

      return () => {
        markers.forEach((m) => m.remove());
        map.remove();
        mapRef.current = null;
      };
    } catch {
      setWebglFailed(true);
    }
  }, [loading, webglFailed, filteredPoints]);

  const flyToPoint = (pt: GeoPoint) => {
    setSelected(pt);
    if (mapRef.current) {
      mapRef.current.flyTo({ center: [pt.longitude, pt.latitude], zoom: 6 });
    }
  };

  if (loading) {
    return (
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          Resolving geographic & infrastructure locations...
        </CardContent>
      </Card>
    );
  }

  if (points.length === 0) {
    return (
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          No geographic signals (GitHub location, WHOIS country, phone region, corporate HQ) found yet.
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => setCategory("all")}
          className={`px-3 py-1 rounded-full text-xs font-medium border ${
            category === "all"
              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
              : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
          }`}
        >
          All Locations ({points.length})
        </button>
        {Object.keys(CATEGORY_COLORS).map((cat) => {
          const count = points.filter((p) => p.category === cat).length;
          if (count === 0) return null;
          return (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              className={`px-3 py-1 rounded-full text-xs font-medium border ${
                category === cat
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
              }`}
            >
              {cat.replace("_", " ")} ({count})
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 h-[460px] rounded-xl overflow-hidden border border-white/10 bg-slate-950 relative">
          {webglFailed ? (
            <WorldMapSvgFallback
              points={filteredPoints}
              arcs={arcs}
              onSelectPoint={setSelected}
            />
          ) : (
            <div ref={mapContainerRef} className="w-full h-full" />
          )}
          {selected && (
            <div className="absolute bottom-3 left-3 right-3 sm:right-auto sm:w-80 rounded-xl border border-white/15 bg-slate-950/90 backdrop-blur-md p-3 text-xs space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-100 truncate">{selected.label}</span>
                <Badge variant="outline" className="text-[10px] border-white/15">
                  {selected.precision}
                </Badge>
              </div>
              <p className="text-muted-foreground">
                {selected.city || selected.country_code || "Resolved coordinates"} ·{" "}
                {Math.round(selected.confidence * 100)}% confidence
              </p>
              <p className="text-[10px] font-mono text-muted-foreground">
                {selected.latitude.toFixed(3)}, {selected.longitude.toFixed(3)} · via {selected.source_module}
              </p>
            </div>
          )}
        </div>

        <div className="h-[460px] overflow-y-auto space-y-2 pr-1">
          {filteredPoints.map((pt) => (
            <button
              key={pt.id}
              type="button"
              onClick={() => flyToPoint(pt)}
              className={`w-full text-left p-3 rounded-xl border transition-colors space-y-1 ${
                selected?.id === pt.id
                  ? "border-indigo-500/50 bg-indigo-500/10"
                  : "border-white/10 bg-white/[0.02] hover:bg-white/[0.05]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-100 flex items-center gap-1.5 truncate">
                  <MapPin className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                  {pt.label}
                </span>
                {pt.country_code && (
                  <Badge variant="outline" className="text-[10px] font-mono border-white/15">
                    {pt.country_code}
                  </Badge>
                )}
              </div>
              <p className="text-[11px] text-muted-foreground flex items-center gap-1">
                <Globe className="w-3 h-3 shrink-0" />
                {pt.city || pt.country_code || "Unknown"}
              </p>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

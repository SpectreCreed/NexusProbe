"use client";

import type { GeoArc, GeoPoint } from "@/lib/types";

function projectLonLat(lon: number, lat: number, width = 800, height = 400) {
  const x = ((lon + 180) / 360) * width;
  const y = ((90 - lat) / 180) * height;
  return { x, y };
}

export default function WorldMapSvgFallback({
  points,
  arcs,
  onSelectPoint,
}: {
  points: GeoPoint[];
  arcs: GeoArc[];
  onSelectPoint?: (pt: GeoPoint) => void;
}) {
  const ptMap = new Map(points.map((p) => [p.id, p]));

  return (
    <div className="relative w-full h-full bg-slate-950 flex items-center justify-center overflow-hidden">
      <svg viewBox="0 0 800 400" className="w-full h-full">
        {/* Subtle graticule grid */}
        {[-60, -30, 0, 30, 60].map((lat) => {
          const { y } = projectLonLat(0, lat);
          return (
            <line
              key={`lat-${lat}`}
              x1={0}
              y1={y}
              x2={800}
              y2={y}
              stroke="rgba(255,255,255,0.06)"
              strokeDasharray="4 4"
            />
          );
        })}
        {[-120, -60, 0, 60, 120].map((lon) => {
          const { x } = projectLonLat(lon, 0);
          return (
            <line
              key={`lon-${lon}`}
              x1={x}
              y1={0}
              x2={x}
              y2={400}
              stroke="rgba(255,255,255,0.06)"
              strokeDasharray="4 4"
            />
          );
        })}

        {/* Arcs */}
        {arcs.map((arc) => {
          const src = ptMap.get(arc.source_point_id);
          const tgt = ptMap.get(arc.target_point_id);
          if (!src || !tgt) return null;
          const p1 = projectLonLat(src.longitude, src.latitude);
          const p2 = projectLonLat(tgt.longitude, tgt.latitude);
          const mx = (p1.x + p2.x) / 2;
          const my = Math.min(p1.y, p2.y) - 30;
          return (
            <path
              key={arc.id}
              d={`M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}`}
              fill="none"
              stroke="rgba(34, 211, 238, 0.45)"
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          );
        })}

        {/* Points */}
        {points.map((pt) => {
          const { x, y } = projectLonLat(pt.longitude, pt.latitude);
          return (
            <g
              key={pt.id}
              onClick={() => onSelectPoint?.(pt)}
              className="cursor-pointer"
            >
              <circle cx={x} cy={y} r={9} fill="rgba(99, 102, 241, 0.25)" />
              <circle cx={x} cy={y} r={4.5} fill="#6366f1" stroke="#e0e7ff" strokeWidth={1.2} />
              <title>{`${pt.label} (${pt.city || pt.country_code || ""})`}</title>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

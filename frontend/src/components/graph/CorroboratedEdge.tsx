"use client";

import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type EdgeProps,
} from "@xyflow/react";

export default function CorroboratedEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  selected,
}: EdgeProps) {
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const confidence = typeof data?.confidence === "number" ? data.confidence : 0.6;
  const relationship = String(data?.relationship || "linked");
  const isNew = Boolean(data?.isNew);

  let stroke = "#64748b";
  let strokeWidth = 1.25;
  let strokeDasharray: string | undefined = "3 4";

  if (confidence >= 0.8) {
    stroke = isNew ? "#22d3ee" : "#10b981";
    strokeWidth = 2.5;
    strokeDasharray = undefined;
  } else if (confidence >= 0.5) {
    stroke = "#f59e0b";
    strokeWidth = 1.8;
    strokeDasharray = "6 3";
  }

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        style={{
          stroke,
          strokeWidth: selected ? strokeWidth + 1 : strokeWidth,
          strokeDasharray,
          opacity: selected ? 1 : 0.82,
        }}
      />
      <EdgeLabelRenderer>
        <div
          style={{
            position: "absolute",
            transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
            pointerEvents: "none",
          }}
          className="px-1.5 py-0.5 rounded bg-slate-950/90 border border-white/10 text-[9px] font-mono text-slate-300 shadow"
        >
          {relationship} · {Math.round(confidence * 100)}%
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

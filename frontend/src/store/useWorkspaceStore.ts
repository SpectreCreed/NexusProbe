import { create } from "zustand";
import type { CaseSummary } from "@/lib/types";

export type ResultCategory =
  | "all"
  | "breaches"
  | "accounts"
  | "profiles"
  | "domain"
  | "public"
  | "professional";

export type ConfidenceFilter = "all" | "high" | "medium" | "low";

export interface ModuleProgressItem {
  module: string;
  status: "queued" | "running" | "completed" | "error" | "rate_limited" | "skipped";
  duration_ms?: number | null;
  findings_count: number;
  error_code?: string | null;
}

interface WorkspaceState {
  commandOpen: boolean;
  setCommandOpen: (open: boolean) => void;
  toggleCommandOpen: () => void;

  resultQuery: string;
  setResultQuery: (q: string) => void;
  resultCategory: ResultCategory;
  setResultCategory: (cat: ResultCategory) => void;
  confidenceFilter: ConfidenceFilter;
  setConfidenceFilter: (c: ConfidenceFilter) => void;
  resetFilters: () => void;

  moduleProgress: Record<string, Record<string, ModuleProgressItem>>;
  upsertModuleProgress: (searchId: string, item: ModuleProgressItem) => void;
  clearModuleProgress: (searchId: string) => void;

  // Phase B: Cases & Graph preferences
  cases: CaseSummary[];
  setCases: (cases: CaseSummary[]) => void;
  activeCaseId: string | null;
  setActiveCaseId: (id: string | null) => void;

  graphMinConfidence: number;
  setGraphMinConfidence: (val: number) => void;
  graphLayout: "concentric" | "dagre";
  setGraphLayout: (layout: "concentric" | "dagre") => void;
  hiddenNodeTypes: string[];
  toggleHiddenNodeType: (nodeType: string) => void;
  pivotInFlightNodeIds: Record<string, boolean>;
  setNodePivoting: (nodeId: string, active: boolean) => void;
}

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  commandOpen: false,
  setCommandOpen: (open) => set({ commandOpen: open }),
  toggleCommandOpen: () => set((s) => ({ commandOpen: !s.commandOpen })),

  resultQuery: "",
  setResultQuery: (q) => set({ resultQuery: q }),
  resultCategory: "all",
  setResultCategory: (cat) => set({ resultCategory: cat }),
  confidenceFilter: "all",
  setConfidenceFilter: (c) => set({ confidenceFilter: c }),
  resetFilters: () =>
    set({ resultQuery: "", resultCategory: "all", confidenceFilter: "all" }),

  moduleProgress: {},
  upsertModuleProgress: (searchId, item) =>
    set((s) => ({
      moduleProgress: {
        ...s.moduleProgress,
        [searchId]: {
          ...(s.moduleProgress[searchId] || {}),
          [item.module]: item,
        },
      },
    })),
  clearModuleProgress: (searchId) =>
    set((s) => {
      const next = { ...s.moduleProgress };
      delete next[searchId];
      return { moduleProgress: next };
    }),

  cases: [],
  setCases: (cases) => set({ cases }),
  activeCaseId: null,
  setActiveCaseId: (id) => set({ activeCaseId: id }),

  graphMinConfidence: 0,
  setGraphMinConfidence: (val) => set({ graphMinConfidence: val }),
  graphLayout: "concentric",
  setGraphLayout: (layout) => set({ graphLayout: layout }),
  hiddenNodeTypes: [],
  toggleHiddenNodeType: (nodeType) =>
    set((s) => ({
      hiddenNodeTypes: s.hiddenNodeTypes.includes(nodeType)
        ? s.hiddenNodeTypes.filter((t) => t !== nodeType)
        : [...s.hiddenNodeTypes, nodeType],
    })),
  pivotInFlightNodeIds: {},
  setNodePivoting: (nodeId, active) =>
    set((s) => ({
      pivotInFlightNodeIds: { ...s.pivotInFlightNodeIds, [nodeId]: active },
    })),
}));

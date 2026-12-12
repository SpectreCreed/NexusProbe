export type CaseStatus = "open" | "in_progress" | "closed" | "archived";
export type CasePriority = "low" | "medium" | "high" | "critical";

export interface CaseSummary {
  id: string;
  title: string;
  description: string;
  status: CaseStatus;
  priority: CasePriority;
  tags: string[];
  search_count?: number;
  note_count?: number;
  created_at: string;
  updated_at: string;
}

export interface CaseNote {
  id: string;
  case_id: string;
  user_id?: string | null;
  title: string;
  content: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
}

export interface TimelineEvent {
  id: string;
  timestamp: string;
  date_display: string;
  date_precision: "year" | "month" | "day" | "exact";
  title: string;
  description: string;
  category: "domain" | "breach" | "code" | "archive" | "academic" | "corporate" | "filing" | "social" | "other";
  severity: "info" | "low" | "medium" | "high" | "critical";
  source_module: string;
  source_url?: string | null;
  entity_label?: string | null;
  search_id?: string | null;
  metadata?: Record<string, any>;
}

export interface TimelineStats {
  total: number;
  by_category: Record<string, number>;
  by_severity: Record<string, number>;
  earliest?: string | null;
  latest?: string | null;
}

export interface GeoPoint {
  id: string;
  label: string;
  category: "ip_infra" | "domain_registrant" | "profile_location" | "phone_region" | "corporate_hq" | "other";
  latitude: number;
  longitude: number;
  country_code?: string | null;
  region?: string | null;
  city?: string | null;
  precision: "country" | "region" | "city" | "exact";
  confidence: number;
  source_module: string;
  entity_id?: string | null;
  search_id?: string | null;
  metadata?: Record<string, any>;
}

export interface GeoArc {
  id: string;
  source_point_id: string;
  target_point_id: string;
  relationship: string;
  confidence: number;
}

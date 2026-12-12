export type RedactionMode = "none" | "partial" | "strict";
export type TlpLevel = "TLP:CLEAR" | "TLP:GREEN" | "TLP:AMBER" | "TLP:RED";
export type RemediationStatus = "todo" | "in_progress" | "done" | "dismissed";

export interface OptOutChallengeResponse {
  request_id: string;
  status: string;
  verification_method: "email_otp" | "dns_txt" | "profile_bio";
  instructions: string;
  expires_at: string;
  challenge_token?: string | null;
}

export interface RemediationItem {
  id: string;
  search_id: string;
  rule_key: string;
  category: string;
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  description: string;
  action_url?: string | null;
  steps: string[];
  impact_points: number;
  status: RemediationStatus;
  source_module?: string | null;
  completed_at?: string | null;
}

export interface RemediationSummary {
  search_id: string;
  target: string;
  exposure_reduction_score: number;
  reclaimed_points: number;
  total_points: number;
  completed_count: number;
  total_count: number;
  remaining_risk_level: "low" | "medium" | "high" | "critical";
  items: RemediationItem[];
}

export interface ShareLinkMetadata {
  id: string;
  resource_type: "search" | "case";
  resource_id: string;
  title?: string | null;
  redaction_mode: RedactionMode;
  has_passphrase: boolean;
  max_views?: number | null;
  view_count: number;
  expires_at: string;
  revoked_at?: string | null;
  last_accessed_at?: string | null;
  created_at: string;
  is_active: boolean;
}

export interface ReportBrandingConfig {
  org_name: string;
  logo_url?: string | null;
  primary_color: string;
  default_tlp: TlpLevel;
  footer_text: string;
}

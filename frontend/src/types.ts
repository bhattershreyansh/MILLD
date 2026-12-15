export interface ChatSource {
  url: string;
  title: string;
}

export interface ChatComplaint {
  id: string;
  category: string;
  status: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  complaints?: ChatComplaint[];
}

export interface ChatResponse {
  conversation_id: string;
  message: string;
  sources: ChatSource[];
  complaints: ChatComplaint[];
}

export interface KnowledgeStatus {
  website_url: string;
  status: string;
  page_count: number;
  chunk_count: number;
  last_synced_at: string | null;
  last_error: string | null;
}

export interface SectionSummary {
  section: string;
  label: string;
  count: number;
  samples: string[];
  urls: string[];
}

export interface KnowledgeScanResponse {
  url: string;
  domain: string;
  total_pages: number;
  sections: SectionSummary[];
  errors: string[];
}

export interface Employee {
  id: number;
  name: string;
  email: string | null;
  department: string;
  is_active: boolean;
  created_at: string;
}

export interface RoutingRule {
  category: string;
  employee_id: number;
  employee_name: string;
  department: string;
}

export interface GoogleSheetsStatus {
  state: "unconfigured" | "connected" | "unavailable" | string;
  configured: boolean;
  connected: boolean;
  spreadsheet_url: string | null;
  worksheet_name: string;
  error: string | null;
}

export interface KnowledgePage {
  url: string;
  title: string;
  text: string;
}

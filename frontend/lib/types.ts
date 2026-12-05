export interface AppUser {
  id: string;
  email: string;
  name: string;
  picture?: string | null;
  color: string;
  has_api_key: boolean;
  calendar_connected: boolean;
}

export interface CalEvent {
  id: string;
  title: string;
  description: string;
  start: string; // ISO UTC
  end: string;
  all_day: boolean;
  timezone: string;
  owner_email: string | null;
  owner_name: string | null;
  owner_color: string;
  created_via: "web" | "mcp" | "external" | string;
  html_link?: string | null;
}

export interface EventInput {
  title: string;
  start: string; // wall-clock "YYYY-MM-DDTHH:mm" in `timezone`
  end: string;
  timezone: string;
  description?: string;
}

export interface Slot {
  start: string;
  end: string;
  label: string;
}

export interface ConflictItem {
  id: string;
  title: string;
  owner_email: string | null;
  owner_name: string | null;
  start: string;
  end: string;
  label: string;
}

export interface ConflictPayload {
  error: "conflict";
  message: string;
  conflicts: ConflictItem[];
  suggestions: Slot[];
  timezone: string;
}

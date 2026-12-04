import type {
  AlertItem,
  AlertOutcome,
  AlertsListResponse,
  CheckRequest,
  CheckResponse,
  FeedbackVote,
  HealthResponse,
  ImportCompsRequest,
  ImportCompsResponse,
  RuntimeSettings,
  RuntimeSettingsUpdate,
  StoredCompsResponse,
  WatchConfig,
  WatchCreateRequest,
  WatchPollResponse,
  WatchUpdateRequest,
} from "../types/api";

class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string | { msg?: string }[] };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
        detail = body.detail.map((d) => d.msg).join("; ");
      }
    } catch {
      // keep default error text
    }
    throw new ApiError(detail, res.status);
  }

  return (await res.json()) as T;
}

export const api = {
  getHealth: () => request<HealthResponse>("/api/health"),

  runCheck: (payload: CheckRequest) =>
    request<CheckResponse>("/api/check", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listWatches: (activeOnly = false) =>
    request<{ watches: WatchConfig[] }>(`/api/watches?active_only=${activeOnly}`).then(
      (r) => r.watches,
    ),

  createWatch: (payload: WatchCreateRequest) =>
    request<WatchConfig>("/api/watches", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateWatch: (watchId: number, payload: WatchUpdateRequest) =>
    request<WatchConfig>(`/api/watches/${watchId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteWatch: (watchId: number) =>
    request<{ deleted: boolean }>(`/api/watches/${watchId}`, {
      method: "DELETE",
    }),

  pollWatch: (watchId: number) =>
    request<WatchPollResponse>(`/api/watches/${watchId}/poll`, {
      method: "POST",
    }),

  listAlerts: (params?: { labeled_only?: boolean; verdict?: string; alert_type?: string }) => {
    const search = new URLSearchParams();
    if (params?.labeled_only) search.set("labeled_only", "true");
    if (params?.verdict) search.set("verdict", params.verdict);
    if (params?.alert_type) search.set("alert_type", params.alert_type);
    const qs = search.toString();
    return request<AlertsListResponse>(`/api/alerts${qs ? `?${qs}` : ""}`);
  },

  recordFeedback: (alertId: number, vote: FeedbackVote, note?: string) =>
    request<AlertItem>(`/api/alerts/${alertId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ vote, note: note?.trim() || undefined }),
    }),

  recordOutcome: (alertId: number, outcome: AlertOutcome, note?: string) =>
    request<AlertItem>(`/api/alerts/${alertId}/outcome`, {
      method: "POST",
      body: JSON.stringify({ outcome, note: note?.trim() || undefined }),
    }),

  getSettings: () => request<RuntimeSettings>("/api/settings"),

  updateSettings: (payload: RuntimeSettingsUpdate) =>
    request<RuntimeSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  listComps: (query?: string) => {
    const qs = query?.trim() ? `?query=${encodeURIComponent(query.trim())}` : "";
    return request<StoredCompsResponse>(`/api/comps${qs}`);
  },

  importComps: (payload: ImportCompsRequest) =>
    request<ImportCompsResponse>("/api/comps/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  seedDemo: () =>
    request<{ watches_created: number; alerts_emitted: number }>("/api/demo/seed", {
      method: "POST",
    }),
};

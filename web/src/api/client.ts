import type {
  AddendumsResponse,
  AgentKey,
  ArticlesResponse,
  Development,
  DevelopmentRequeueResponse,
  DevelopmentsListResponse,
  DevelopmentStatus,
  FeedbackRecord,
  FeedbackSubmitRequest,
  GoalConfig,
  GoalUpdateRequest,
  NotificationAction,
  NotificationActionResponse,
  NotificationsResponse,
  PodcastsResponse,
  ResearchArticle,
  RevertNotificationResponse,
  SiteMutationResponse,
  SitesResponse,
  SiteTrustLinksResponse,
  SystemStatusResponse,
  UserNotification,
  WorkflowRun,
  WorkflowRunsResponse,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: init?.credentials ?? "same-origin",
    // Keep same-origin Referer on API calls so ACA Built-in Entra Auth (Easy Auth)
    // CSRF checks accept browser POST mutations while never leaking Referer cross-origin.
    referrerPolicy: init?.referrerPolicy ?? "same-origin",
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    const rawText = await response.text().catch(() => "");
    if (rawText.trim()) {
      try {
        const data = JSON.parse(rawText) as { detail?: unknown; message?: unknown };
        if (typeof data.detail === "string" && data.detail.trim()) {
          detail = data.detail;
        } else if (Array.isArray(data.detail) && data.detail.length > 0) {
          const msgs = data.detail
            .map((item) =>
              item && typeof item === "object" && "msg" in item && typeof item.msg === "string"
                ? item.msg
                : "",
            )
            .filter(Boolean);
          if (msgs.length > 0) {
            detail = msgs.join("; ");
          }
        } else if (typeof data.message === "string" && data.message.trim()) {
          detail = data.message;
        } else {
          detail = rawText.trim();
        }
      } catch {
        detail = rawText.trim();
      }
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  getArticles(params?: { page?: number; pageSize?: number; search?: string }): Promise<ArticlesResponse> {
    const query = new URLSearchParams();
    query.set("page", String(params?.page ?? 1));
    query.set("page_size", String(params?.pageSize ?? 5));
    if (params?.search && params.search.trim()) {
      query.set("search", params.search.trim());
    }
    return requestJson<ArticlesResponse>(`/api/articles?${query.toString()}`);
  },

  getArticle(articleId: string): Promise<ResearchArticle> {
    return requestJson<ResearchArticle>(`/api/articles/${encodeURIComponent(articleId)}`);
  },

  fetchDevelopments(params?: {
    status?: DevelopmentStatus;
    limit?: number;
  }): Promise<DevelopmentsListResponse> {
    const query = new URLSearchParams();
    if (params?.status) {
      query.set("status", params.status);
    }
    if (typeof params?.limit === "number") {
      query.set("limit", String(params.limit));
    }
    const qs = query.toString();
    return requestJson<DevelopmentsListResponse>(
      qs ? `/api/developments?${qs}` : "/api/developments",
    );
  },

  getDevelopment(developmentId: string): Promise<Development> {
    return requestJson<Development>(
      `/api/developments/${encodeURIComponent(developmentId)}`,
    );
  },

  requeueDevelopment(developmentId: string): Promise<DevelopmentRequeueResponse> {
    return requestJson<DevelopmentRequeueResponse>(
      `/api/developments/${encodeURIComponent(developmentId)}/requeue`,
      {
        method: "POST",
      },
    );
  },

  requeueCrawlItem(itemId: string): Promise<Record<string, unknown>> {
    return requestJson<Record<string, unknown>>(
      `/api/crawls/${encodeURIComponent(itemId)}/requeue`,
      {
        method: "POST",
      },
    );
  },

  getSites(): Promise<SitesResponse> {
    return requestJson<SitesResponse>("/api/sites");
  },

  addSite(payload: { name: string; url: string; description?: string }): Promise<SiteMutationResponse> {
    return requestJson<SiteMutationResponse>("/api/sites", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  decideSite(
    siteId: string,
    action: "include" | "exclude",
    reason?: string,
  ): Promise<SiteMutationResponse> {
    return requestJson<SiteMutationResponse>(`/api/sites/${encodeURIComponent(siteId)}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, ...(reason ? { reason } : {}) }),
    });
  },

  setSiteTrustLinks(
    siteId: string,
    trustLinkedSites: boolean,
  ): Promise<SiteTrustLinksResponse> {
    return requestJson<SiteTrustLinksResponse>(
      `/api/sites/${encodeURIComponent(siteId)}/trust-links`,
      {
        method: "PATCH",
        body: JSON.stringify({ trust_linked_sites: trustLinkedSites }),
      },
    );
  },

  getPodcasts(): Promise<PodcastsResponse> {
    return requestJson<PodcastsResponse>("/api/podcasts");
  },

  actOnUnreachableAlert(
    siteId: string,
    action: NotificationAction,
  ): Promise<NotificationActionResponse> {
    return requestJson<NotificationActionResponse>(
      `/api/notifications/${encodeURIComponent(siteId)}/action`,
      {
        method: "POST",
        body: JSON.stringify({ action }),
      },
    );
  },

  fetchNotifications(includeAcknowledged = false): Promise<NotificationsResponse> {
    const query = new URLSearchParams();
    query.set("include_acknowledged", String(includeAcknowledged));
    return requestJson<NotificationsResponse>(`/api/notifications?${query.toString()}`);
  },

  acknowledgeNotification(notificationId: string): Promise<UserNotification> {
    return requestJson<UserNotification>(
      `/api/notifications/${encodeURIComponent(notificationId)}/acknowledge`,
      {
        method: "POST",
      },
    );
  },

  revertNotification(notificationId: string): Promise<RevertNotificationResponse> {
    return requestJson<RevertNotificationResponse>(
      `/api/notifications/${encodeURIComponent(notificationId)}/revert`,
      {
        method: "POST",
      },
    );
  },

  submitFeedback(payload: FeedbackSubmitRequest): Promise<FeedbackRecord> {
    return requestJson<FeedbackRecord>("/api/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getGoals(): Promise<GoalConfig> {
    return requestJson<GoalConfig>("/api/goals");
  },

  updateGoals(payload: GoalUpdateRequest): Promise<GoalConfig> {
    return requestJson<GoalConfig>("/api/goals", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getAddendums(): Promise<AddendumsResponse> {
    return requestJson<AddendumsResponse>("/api/addendums");
  },

  getStatus(): Promise<SystemStatusResponse> {
    return requestJson<SystemStatusResponse>("/api/status");
  },

  getWorkflowRuns(limit = 20): Promise<WorkflowRunsResponse> {
    return requestJson<WorkflowRunsResponse>(`/api/workflows/runs?limit=${limit}`);
  },

  runWorkflow(
    workflow: AgentKey,
    payload?: { message?: string; site_ids?: string[]; max_items?: number },
  ): Promise<WorkflowRun> {
    return requestJson<WorkflowRun>(`/api/workflows/${encodeURIComponent(workflow)}/run`, {
      method: "POST",
      ...(payload ? { body: JSON.stringify(payload) } : {}),
    });
  },
};

export function fetchNotifications(includeAcknowledged = false): Promise<NotificationsResponse> {
  return apiClient.fetchNotifications(includeAcknowledged);
}

export function acknowledgeNotification(notificationId: string): Promise<UserNotification> {
  return apiClient.acknowledgeNotification(notificationId);
}

export function revertNotification(notificationId: string): Promise<RevertNotificationResponse> {
  return apiClient.revertNotification(notificationId);
}

export function fetchDevelopments(params?: {
  status?: DevelopmentStatus;
  limit?: number;
}): Promise<DevelopmentsListResponse> {
  return apiClient.fetchDevelopments(params);
}

export function requeueDevelopment(
  developmentId: string,
): Promise<DevelopmentRequeueResponse> {
  return apiClient.requeueDevelopment(developmentId);
}

export function requeueCrawlItem(itemId: string): Promise<Record<string, unknown>> {
  return apiClient.requeueCrawlItem(itemId);
}

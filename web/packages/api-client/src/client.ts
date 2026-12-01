import type {
  AdminUser,
  AdminUserCreate,
  AdminUserUpdate,
  AnswerAnalysis,
  AnswerItem,
  ChatRequest,
  ChatResponse,
  CheckAnswerResult,
  Conversation,
  DailyReport,
  Envelope,
  Exam,
  ExamPaper,
  ExamUpdate,
  FeedbackItem,
  FeedbackType,
  FileItem,
  FileRef,
  GradingTask,
  KnowledgePoint,
  KnowledgePointCreate,
  KnowledgePointUpdate,
  Message,
  MessageFeedback,
  Metrics,
  MyExam,
  MyScore,
  Notice,
  NoticeCreate,
  NoticeUpdate,
  PageData,
  PageQuery,
  Paper,
  PaperAssembleRequest,
  PaperAssembleResult,
  PaperQuestion,
  PaperValidation,
  ParticipantList,
  Question,
  QuestionCreate,
  QuestionGenerateRequest,
  QuestionStats,
  Report,
  ReviewItem,
  ScoreRelease,
  ScoreRow,
  SubmitResult,
  Task,
  TaskRef,
  Token,
  UnreadCount,
  UserBrief,
  UserOptions,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly code: number,
    message: string,
    readonly traceId = "-",
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let baseUrl = "/api/v1";
let tokenGetter: (() => string | null) | null = null;
let unauthorizedHandler: (() => void) | null = null;

/** 应用启动时调用一次：注入网关地址与登录态读取方式。 */
export function configureApi(options: {
  baseUrl?: string;
  getToken?: () => string | null;
  onUnauthorized?: () => void;
}): void {
  if (options.baseUrl) baseUrl = options.baseUrl.replace(/\/$/, "");
  if (options.getToken) tokenGetter = options.getToken;
  if (options.onUnauthorized) unauthorizedHandler = options.onUnauthorized;
}

function qs(params?: object): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => search.append(key, String(v)));
    else search.append(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenGetter?.();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = authHeaders();
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;

  const response = await fetch(`${baseUrl}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });

  if (response.status === 204) return undefined as T;
  const payload = (await response.json()) as Envelope<T>;
  if (!response.ok || payload.code !== 0) {
    if (response.status === 401) unauthorizedHandler?.();
    throw new ApiError(
      payload.code ?? response.status,
      payload.message ?? `请求失败 ${response.status}`,
      payload.trace_id,
      payload.data,
    );
  }
  return payload.data;
}

async function requestBlob(
  path: string,
  options: RequestOptions = {},
): Promise<{ blob: Blob; filename: string }> {
  const headers = authHeaders();
  const response = await fetch(`${baseUrl}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });

  if (!response.ok) {
    let payload: Envelope<unknown> | null = null;
    try {
      payload = (await response.json()) as Envelope<unknown>;
    } catch {
      payload = null;
    }
    throw new ApiError(
      payload?.code ?? response.status,
      payload?.message ?? `请求失败 ${response.status}`,
      payload?.trace_id,
    );
  }

  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? "export.xlsx",
  };
}

export type ChatEventType = "meta" | "intent" | "thinking" | "token" | "done" | "blocked";

export interface ChatEvent {
  type: ChatEventType;
  data: string;
}

/** SSE 流式对话：收到 blocked 必须立即停止渲染并遮蔽已输出内容。 */
export async function streamChat(
  body: ChatRequest,
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const headers = authHeaders();
  headers.Accept = "text/event-stream";

  const response = await fetch(`${baseUrl}/xoe/chat/stream`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    throw new ApiError(response.status, "流式连接失败");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const chunk = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);

      let event = "message";
      const data: string[] = [];
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trim());
      }
      if (data.length > 0) onEvent({ type: event as ChatEventType, data: data.join("\n") });

      boundary = buffer.indexOf("\n\n");
    }
  }
}

export const api = {
  auth: {
    login: (body: { account: string; password: string }) =>
      request<Token>("/auth/login", { method: "POST", body }),
    me: () => request<UserBrief>("/auth/me"),
    refresh: () => request<Token>("/auth/refresh", { method: "POST" }),
  },
  questions: {
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<Question>>(`/questions${qs(params)}`),
    get: (id: number) => request<Question>(`/questions/${id}`),
    create: (body: QuestionCreate, key?: string) =>
      request<Question>("/questions", { method: "POST", body, idempotencyKey: key }),
    update: (id: number, body: QuestionCreate) =>
      request<Question>(`/questions/${id}`, { method: "PUT", body }),
    remove: (id: number) => request<null>(`/questions/${id}`, { method: "DELETE" }),
    random: (params: Record<string, unknown>) =>
      request<Question>(`/questions/random${qs(params)}`),
    checkAnswer: (id: number, body: { answer: string; duration_ms?: number; change_cnt?: number }) =>
      request<CheckAnswerResult>(`/questions/${id}/check-answer`, { method: "POST", body }),
    generate: (body: QuestionGenerateRequest, key?: string) =>
      request<TaskRef>("/questions/generate", { method: "POST", body, idempotencyKey: key }),
    publish: (id: number) =>
      request<Question>(`/questions/${id}/publish`, { method: "POST" }),
    archive: (id: number) =>
      request<Question>(`/questions/${id}/archive`, { method: "POST" }),
    review: (id: number, body: { decision: "PASS" | "REJECT"; reason?: string }) =>
      request<Question>(`/questions/${id}/review-decision`, { method: "POST", body }),
    startAIReview: (id: number) =>
      request<TaskRef>(`/questions/${id}/review`, { method: "POST" }),
    generateAnalysis: (id: number) =>
      request<TaskRef>(`/questions/${id}/analysis`, { method: "POST" }),
    answerAnalysis: (id: number, body: { answer: string }) =>
      request<AnswerAnalysis>(`/questions/${id}/answer-analysis`, { method: "POST", body }),
    export: (params: Record<string, unknown>) =>
      requestBlob(`/questions/export${qs(params)}`),
    import: async (file: File, mode = "EXCEL") => {
      const form = new FormData();
      form.append("file", file);
      form.append("mode", mode);
      const headers: Record<string, string> = {};
      const token = tokenGetter?.();
      if (token) headers.Authorization = `Bearer ${token}`;
      const response = await fetch(`${baseUrl}/questions/import`, {
        method: "POST",
        headers,
        body: form,
      });
      const payload = (await response.json()) as Envelope<TaskRef>;
      if (!response.ok || payload.code !== 0) {
        throw new ApiError(payload.code, payload.message, payload.trace_id, payload.data);
      }
      return payload.data;
    },
    stats: (params?: Record<string, unknown>) =>
      request<QuestionStats>(`/questions/stats${qs(params)}`),
  },
  knowledgePoints: {
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<KnowledgePoint>>(`/knowledge-points${qs(params)}`),
    get: (id: number) => request<KnowledgePoint>(`/knowledge-points/${id}`),
    create: (body: KnowledgePointCreate) =>
      request<KnowledgePoint>("/knowledge-points", { method: "POST", body }),
    update: (id: number, body: KnowledgePointUpdate) =>
      request<KnowledgePoint>(`/knowledge-points/${id}`, { method: "PUT", body }),
    remove: (id: number) =>
      request<null>(`/knowledge-points/${id}`, { method: "DELETE" }),
  },
  notices: {
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<Notice>>(`/notices${qs(params)}`),
    get: (noticeId: number) => request<Notice>(`/notices/${noticeId}`),
    create: (body: NoticeCreate) =>
      request<Notice>("/notices", { method: "POST", body }),
    update: (noticeId: number, body: NoticeUpdate) =>
      request<Notice>(`/notices/${noticeId}`, { method: "PUT", body }),
    withdraw: (noticeId: number) =>
      request<Notice>(`/notices/${noticeId}/withdraw`, { method: "POST" }),
    markRead: (noticeId: number) =>
      request<UnreadCount>(`/notices/${noticeId}/read`, { method: "POST" }),
    unreadCount: () => request<UnreadCount>("/notices/unread-count"),
  },
  papers: {
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<Paper>>(`/papers${qs(params)}`),
    create: (body: { name: string; grade: string; subject: string; description?: string }) =>
      request<Paper>("/papers", { method: "POST", body }),
    get: (id: number) => request<Paper>(`/papers/${id}`),
    update: (id: number, body: { name: string; grade: string; subject: string; description?: string }) =>
      request<Paper>(`/papers/${id}`, { method: "PUT", body }),
    setQuestions: (id: number, items: PaperQuestion[]) =>
      request<Paper>(`/papers/${id}/questions`, { method: "PUT", body: { items } }),
    validate: (id: number) =>
      request<PaperValidation>(`/papers/${id}/validate`, { method: "POST" }),
    publish: (id: number) => request<Paper>(`/papers/${id}/publish`, { method: "POST" }),
    assemble: (id: number, body: PaperAssembleRequest) =>
      request<PaperAssembleResult>(`/papers/${id}/assemble`, { method: "POST", body }),
    duplicate: (id: number) => request<Paper>(`/papers/${id}/duplicate`, { method: "POST" }),
    archive: (id: number) => request<Paper>(`/papers/${id}/archive`, { method: "POST" }),
    remove: (id: number) => request<null>(`/papers/${id}`, { method: "DELETE" }),
    export: (id: number) => requestBlob(`/papers/${id}/export${qs({ format: "docx" })}`),
  },
  exams: {
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<Exam>>(`/exams${qs(params)}`),
    my: (params?: PageQuery) => request<PageData<MyExam>>(`/exams/my${qs(params)}`),
    create: (body: { paper_id: number; name: string; start_at?: string; end_at?: string }) =>
      request<Exam>("/exams", { method: "POST", body }),
    get: (id: number) => request<Exam>(`/exams/${id}`),
    update: (id: number, body: ExamUpdate) =>
      request<Exam>(`/exams/${id}`, { method: "PUT", body }),
    start: (id: number) => request<Exam>(`/exams/${id}/start`, { method: "POST" }),
    finish: (id: number) => request<Exam>(`/exams/${id}/finish`, { method: "POST" }),
    remove: (id: number) => request<null>(`/exams/${id}`, { method: "DELETE" }),
    paper: (id: number) => request<ExamPaper>(`/exams/${id}/paper`),
    participants: (id: number, params?: PageQuery) =>
      request<ParticipantList>(`/exams/${id}/participants${qs(params)}`),
    setParticipants: (id: number, studentIds: number[]) =>
      request<ParticipantList>(`/exams/${id}/participants`, {
        method: "PUT",
        body: { student_ids: studentIds },
      }),
    submit: (id: number, answers: AnswerItem[], key?: string) =>
      request<SubmitResult>(`/exams/${id}/submit`, {
        method: "POST",
        body: { answers },
        idempotencyKey: key,
      }),
    grade: (id: number) => request<GradingTask>(`/exams/${id}/grade`, { method: "POST" }),
    gradeProgress: (id: number) => request<GradingTask>(`/exams/${id}/grade/tasks`),
    reviewQueue: (id: number, params?: PageQuery & Record<string, unknown>) =>
      request<{ items: ReviewItem[]; total: number }>(
        `/exams/${id}/review-queue${qs(params)}`,
      ),
    score: (examId: number, answerId: number, body: { score: number; reason: string }) =>
      request<ReviewItem>(`/exams/${examId}/answers/${answerId}/score`, {
        method: "PUT",
        body,
      }),
    publishScores: (id: number) =>
      request<ScoreRelease>(`/exams/${id}/publish-scores`, { method: "POST" }),
    withdrawScores: (id: number) =>
      request<ScoreRelease>(`/exams/${id}/withdraw-scores`, { method: "POST" }),
    myScore: (id: number) => request<MyScore>(`/exams/${id}/my-score`),
    report: (id: number) => request<Report>(`/exams/${id}/report`),
    scores: (id: number, params?: PageQuery & Record<string, unknown>) =>
      request<PageData<ScoreRow>>(`/exams/${id}/scores${qs(params)}`),
    export: (id: number) => requestBlob(`/exams/${id}/export${qs({ format: "xlsx" })}`),
  },
  xoe: {
    chat: (body: ChatRequest) => request<ChatResponse>("/xoe/chat", { method: "POST", body }),
    streamChat,
    conversations: (params?: PageQuery) =>
      request<PageData<Conversation>>(`/xoe/conversations${qs(params)}`),
    messages: (conversationId: number, params?: PageQuery) =>
      request<PageData<Message>>(`/xoe/conversations/${conversationId}/messages${qs(params)}`),
    suggest: (q: string) => request<{ items: string[] }>(`/xoe/suggest${qs({ q })}`),
    followUps: (messageId: number) =>
      request<{ items: string[] }>(`/xoe/follow-ups${qs({ message_id: messageId })}`),
    dailyReport: (date?: string) =>
      request<DailyReport>(`/xoe/daily-report${qs({ date })}`),
    feedback: (
      messageId: number,
      body: { type: FeedbackType; correction?: string; reason?: string },
    ) =>
      request<MessageFeedback>(`/xoe/messages/${messageId}/feedback`, {
        method: "POST",
        body,
      }),
    feedbacks: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<FeedbackItem>>(`/xoe/feedbacks${qs(params)}`),
    processFeedback: (id: number) =>
      request<MessageFeedback>(`/xoe/feedbacks/${id}/process`, { method: "POST" }),
  },
  files: {
    upload: async (file: File, bizType: "LESSON_PLAN" | "IMPORT" | "OTHER" = "OTHER") => {      const form = new FormData();
      form.append("file", file);
      form.append("biz_type", bizType);
      const headers: Record<string, string> = {};
      const token = tokenGetter?.();
      if (token) headers.Authorization = `Bearer ${token}`;
      const response = await fetch(`${baseUrl}/files`, { method: "POST", headers, body: form });
      const payload = (await response.json()) as Envelope<FileRef>;
      if (!response.ok || payload.code !== 0) {
        throw new ApiError(payload.code, payload.message, payload.trace_id);
      }
      return payload.data;
    },
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<FileItem>>(`/files${qs(params)}`),
    get: (fileId: number) => request<FileItem>(`/files/${fileId}`),
    remove: (fileId: number) =>
      request<void>(`/files/${fileId}`, { method: "DELETE" }),
    download: (fileId: number) => requestBlob(`/files/${fileId}/download`),
  },
  tasks: {
    get: (taskId: number) => request<Task>(`/tasks/${taskId}`),
    list: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<Task>>(`/tasks${qs(params)}`),
    retry: (taskId: number) =>
      request<TaskRef>(`/tasks/${taskId}/retry`, { method: "POST" }),
  },
  admin: {
    metricsOverview: () => request<Metrics>("/admin/metrics/overview"),
    users: (params?: PageQuery & Record<string, unknown>) =>
      request<PageData<AdminUser>>(`/admin/users${qs(params)}`),
    userOptions: () => request<UserOptions>("/admin/users/options"),
    createUser: (body: AdminUserCreate) =>
      request<AdminUser>("/admin/users", { method: "POST", body }),
    updateUser: (userId: number, body: AdminUserUpdate) =>
      request<AdminUser>(`/admin/users/${userId}`, { method: "PUT", body }),
    resetUserPassword: (userId: number, password: string) =>
      request<void>(`/admin/users/${userId}/reset-password`, {
        method: "POST",
        body: { password },
      }),
  },
};

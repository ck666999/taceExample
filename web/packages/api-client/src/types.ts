/**
 * 与 docs/openapi.yaml 对齐的核心类型（手写维护）。
 * 完整类型可用 `pnpm gen:api` 生成 schema.d.ts，二者不冲突：
 * 本文件只覆盖前端实际消费的字段，避免生成物体积影响可读性。
 */

export interface Envelope<T> {
  code: number;
  message: string;
  trace_id: string;
  data: T;
}

export interface PageData<T> {
  list: T[];
  page: number;
  page_size: number;
  total: number;
}

export interface PageQuery {
  page?: number;
  page_size?: number;
}

export type QuestionType = "SINGLE" | "MULTI" | "JUDGE" | "FILL" | "SHORT" | "CALC";
export type QuestionSource = "AI" | "MANUAL" | "IMPORT";
export type QualityStatus = "PENDING" | "PASS" | "LOW" | "REVIEWING";
export type PublishStatus = "DRAFT" | "PUBLISHED" | "ARCHIVED";
export type TaskStatus = "PENDING" | "RUNNING" | "SUCCESS" | "FAILED" | "CANCELED";
export type PaperStatus = "DRAFT" | "PUBLISHED" | "ARCHIVED";
export type ExamStatus = "CREATED" | "ONGOING" | "FINISHED" | "GRADED";
export type ChatMode = "GUIDED" | "DIRECT";
export type Intent = "GENERATE" | "GRADE" | "EXPLAIN" | "SUPPORT";

export interface Option {
  key: string;
  content: string;
}

export interface Question {
  id: number;
  stem: string;
  answer: string;
  analysis: string | null;
  grade: string;
  subject: string;
  type: QuestionType;
  difficulty: number;
  source: QuestionSource;
  quality_status: QualityStatus;
  publish_status: PublishStatus;
  options: Option[];
  kp_ids: number[];
  created_at: string;
}

export interface QuestionCreate {
  stem: string;
  answer: string;
  analysis?: string | null;
  grade: string;
  subject: string;
  type: QuestionType;
  difficulty?: number;
  options?: Array<Option & { is_correct?: boolean }>;
  kp_ids: number[];
}

export interface QuestionGenerateRequest {
  mode?: "PARAM" | "FILE";
  file_id?: number | null;
  grade: string;
  subject: string;
  type: QuestionType;
  difficulty?: number;
  kp_ids?: number[];
  count?: number;
  async?: boolean;
}

export interface CheckAnswerResult {
  question_id: number;
  correct: boolean | null;
  expected: string;
  explain: string | null;
}

export interface ReviewIssue {
  category: string;
  suggestion: string;
}

export interface AnswerAnalysis {
  question_id: number;
  correct: boolean | null;
  knowledge_points: string[];
  error_type: string | null;
  better_solution: string | null;
  next_steps: string[];
}

export interface PaperQuestion {
  question_id: number;
  score: number;
  sort_no: number;
}

export interface Paper {
  id: number;
  name: string;
  description?: string | null;
  grade: string;
  subject: string;
  total_score: number;
  status: PaperStatus;
  questions: PaperQuestion[];
}

export interface ValidationIssue {
  code: string;
  level: "INFO" | "WARN" | "ERROR";
  message: string;
  question_ids: number[];
}

export interface PaperValidation {
  passed: boolean;
  issues: ValidationIssue[];
}

export type AssembleMode = "APPEND" | "REPLACE";

export interface AssembleRule {
  count: number;
  type?: QuestionType | null;
  kp_ids?: number[];
  min_difficulty?: number | null;
  max_difficulty?: number | null;
  score: number;
}

export interface PaperAssembleRequest {
  rules: AssembleRule[];
  mode?: AssembleMode;
  preview?: boolean;
}

export interface AssembleItem {
  question_id: number;
  stem: string;
  type: QuestionType;
  difficulty: number;
  score: number;
  sort_no: number;
  kp_ids: number[];
}

export interface PaperAssembleResult {
  preview: boolean;
  paper_id: number;
  items: AssembleItem[];
  total_score: number;
  question_count: number;
}

export interface Exam {
  id: number;
  paper_id: number;
  name: string;
  status: ExamStatus;
  start_at: string | null;
  end_at: string | null;
}

export interface ExamUpdate {
  name: string;
  start_at?: string | null;
  end_at?: string | null;
}

export interface MyExam {
  exam_id: number;
  name: string;
  status: ExamStatus;
  start_at: string | null;
  end_at: string | null;
  submitted: boolean;
  submitted_at: string | null;
  total_score: number | null;
}

export interface Participant {
  student_id: number;
  name: string;
  class_code: string | null;
}

export interface ParticipantList {
  items: Participant[];
  total: number;
}

export interface ReportStats {
  avg: number;
  max: number;
  min: number;
  pass_rate: number;
}

export interface QuestionStat {
  question_id: number;
  correct_rate: number;
  avg_score: number;
}

export interface ScoreBucket {
  label: string;
  min_score: number;
  max_score: number;
  count: number;
  ratio: number;
}

export interface KnowledgePointStat {
  kp_id: number;
  name: string;
  correct_rate: number;
  avg_score: number;
  full_score: number;
}

export interface Report {
  exam_id: number;
  stats: ReportStats;
  questions: QuestionStat[];
  suggestions: string[];
  score_distribution: ScoreBucket[];
  knowledge_points: KnowledgePointStat[];
}

export interface ScoreRelease {
  exam_id: number;
  status: ExamStatus;
  published: boolean;
}

export interface MyScoreQuestion {
  question_id: number;
  sort_no: number;
  stem: string;
  type: QuestionType;
  max_score: number;
  score: number;
  answer: string;
  correct_answer: string;
  analysis: string;
}

export interface MyScore {
  exam_id: number;
  name: string;
  total_score: number;
  full_score: number;
  questions: MyScoreQuestion[];
}

export interface ScoreRow {
  student_id: number;
  name: string;
  total_score: number | null;
  objective_score: number | null;
  subjective_score: number | null;
  status: "PENDING" | "GRADING" | "REVIEWING" | "DONE";
}

export interface ExamQuestion {
  question_id: number;
  stem: string;
  type: QuestionType;
  score: number;
  sort_no: number;
  options: Option[];
}

export interface ExamPaper {
  exam_id: number;
  name: string;
  total_score: number;
  duration_minutes: number;
  questions: ExamQuestion[];
}

export interface AnswerItem {
  question_id: number;
  answer: string;
  duration_ms?: number | null;
  change_cnt?: number;
}

export interface SubmitResult {
  submitted: boolean;
  count: number;
  submitted_at: string;
}

export interface GradingTask {
  task_id: number;
  exam_id: number;
  status: TaskStatus;
  total: number;
  done: number;
  failed: number;
}

export interface RubricItem {
  item: string;
  score: number;
  max: number;
  reason: string;
}

export interface ReviewItem {
  answer_id: number;
  question_id: number;
  student_id: number;
  stem: string;
  type: string;
  answer: string;
  score: number | null;
  max_score: number;
  confidence: number | null;
  needs_human: boolean;
  rubric: RubricItem[];
}

export interface Citation {
  type: "TEXTBOOK" | "QUESTION" | "KNOWLEDGE";
  title: string;
  location: string;
  snippet: string;
}

export interface ChatRequest {
  conversation_id?: number | null;
  message: string;
  mode?: ChatMode;
  grade?: string | null;
  subject?: string | null;
}

export interface ChatResponse {
  conversation_id: number;
  message_id: number;
  intent: Intent;
  content: string;
  citations: Citation[];
  usage: { tokens_in: number; tokens_out: number; latency_ms: number };
}

export interface Conversation {
  id: number;
  title: string | null;
  last_intent: string | null;
  updated_at: string;
}

export interface Message {
  id: number;
  role: "user" | "assistant" | "system";
  content: string;
  intent: string | null;
  citations: Citation[];
  blocked: boolean;
  created_at: string;
}

export type FeedbackType = "ACCURATE" | "INACCURATE" | "CORRECTION";
export type FeedbackStatus = "PENDING" | "PROCESSED";

export interface MessageFeedback {
  feedback_id: number;
  message_id: number;
  type: FeedbackType;
  status: FeedbackStatus;
}

export interface FeedbackItem {
  feedback_id: number;
  message_id: number;
  conversation_id: number;
  user_id: number;
  type: FeedbackType;
  status: FeedbackStatus;
  reason: string | null;
  correction: string | null;
  message_content: string;
  created_at: string;
}

export interface DailyReport {
  date: string;
  practice_count: number;
  correct_rate: number;
  weak_points: string[];
  mood_summary: string | null;
  highlights: string[];
}

export interface FileRef {
  file_id: number;
  name: string;
  size: number;
  content_type: string;
  url: string;
}

export interface FileItem extends FileRef {
  biz_type: string;
  uploaded_by: number | null;
  created_at: string | null;
}

export interface Task {
  id: number;
  biz_type: string;
  biz_key: string;
  status: TaskStatus;
  retry_cnt: number;
  error_msg: string | null;
  payload_json: Record<string, unknown> | null;
  result_json: Record<string, unknown> | null;
  created_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface TaskRef {
  task_id: number;
  status: TaskStatus;
}

export interface Metrics {
  active_users: number;
  questions_created: number;
  papers_created: number;
  exams_graded: number;
  avg_first_token_ms: number;
  cost_cny: number;
}

export interface AdminUser {
  id: number;
  account: string;
  name: string;
  role: string;
  grade_code: string | null;
  class_code: string | null;
  status: number;
  last_login_at: string | null;
  created_at: string | null;
}

export interface AdminUserCreate {
  account: string;
  password: string;
  name: string;
  role: string;
  grade_code?: string | null;
  class_code?: string | null;
  status?: number;
}

export interface AdminUserUpdate {
  name?: string;
  role?: string;
  grade_code?: string | null;
  class_code?: string | null;
  status?: number;
}

export interface UserOptions {
  roles: string[];
  grades: string[];
  classes: string[];
}

export interface Notice {
  id: number;
  title: string;
  content: string;
  scope: string;
  grade_code: string | null;
  class_code: string | null;
  status: string;
  publisher_id: number;
  publisher_name: string | null;
  published_at: string | null;
  created_at: string | null;
  is_read: boolean;
  read_count: number;
}

export interface NoticeCreate {
  title: string;
  content: string;
  scope?: string;
  grade_code?: string | null;
  class_code?: string | null;
}

export type NoticeUpdate = Partial<NoticeCreate>;

export interface UnreadCount {
  count: number;
}

export interface KnowledgePoint {
  id: number;
  code: string;
  name: string;
  subject: string;
  parent_id: number | null;
  level: number;
  is_atomic: boolean;
}

export interface KnowledgePointCreate {
  code: string;
  name: string;
  subject: string;
  parent_id?: number | null;
  level?: number | null;
  is_atomic?: boolean;
}

export type KnowledgePointUpdate = Partial<KnowledgePointCreate>;

export interface QuestionStats {
  total: number;
  by_publish_status: Record<string, number>;
  by_quality_status: Record<string, number>;
  by_type: Record<string, number>;
  by_difficulty: Record<string, number>;
}

export interface ImportRowError {
  row: number;
  field?: string | null;
  code: string;
  message: string;
}

export interface ImportReport {
  total: number;
  success: number;
  failed: number;
  errors: ImportRowError[];
}

export interface UserBrief {
  id: number;
  name: string;
  role: string;
  tenant_id: number;
  /** 后端按角色计算的权限码，前端据此生成菜单与路由守卫 */
  permissions?: string[];
}

export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserBrief;
}

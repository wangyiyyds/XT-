export interface User {
  id: number;
  phone: string;
  nickname: string;
  avatar_url: string | null;
  plan_type: string;
  monthly_quota: number;
  used_quota: number;
  status: string;
  runtime_enabled: boolean;
  is_admin: boolean;
  role_ready: boolean;
  role_key: string;
  role_title: string;
  role_description: string;
  persona_completed_at: string | null;
  created_at: string;
}

export interface PersonaDraft {
  name: string;
  onboarding_step: number;
  positioning: {
    identity_labels: string[];
    expertise: string;
    experience_years: number | null;
    audience: string;
  };
  proof: {
    industry_experience: string;
    service_count: number | null;
    achievement: string;
    interview_count: number | null;
    title: string;
    confirmed: boolean;
  };
  story: {
    user_story: string;
    related_difficulty: string;
    motivation: string;
    mission: string;
  };
  voice: {
    catchphrases: string[];
    tone: string;
    habits: string;
    forbidden_expressions: string[];
    relationship: string;
  };
  local_trust: {
    city: string;
    local_years: number | null;
    local_cases: string;
    local_topics: string;
    common_questions: string;
  };
  values: {
    principles: string;
    forbidden_claims: string[];
    promise_policy: string;
    memorable_sentence: string;
  };
}

export interface PersonaRecord {
  id: number;
  name: string;
  status: "draft" | "active";
  positioning_json: PersonaDraft["positioning"];
  proof_json: PersonaDraft["proof"];
  story_json: PersonaDraft["story"];
  voice_json: PersonaDraft["voice"];
  local_trust_json: PersonaDraft["local_trust"];
  values_json: PersonaDraft["values"];
  compiled_description: string;
  version: number;
  onboarding_step: number;
  activated_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PersonaPreview {
  compiled_description: string;
  checklist: Record<string, boolean>;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export interface RegistrationApplicationSubmittedResponse {
  application_id: number;
  status: "pending";
  message: string;
}

export interface RegistrationApplication {
  id: number;
  phone: string;
  nickname: string;
  status: string;
  runtime_enabled: boolean;
  runtime_status_changed_at: string | null;
  runtime_status_changed_by_agent_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface TopicCandidate {
  title: string;
  angle: string;
}

export interface TopicPerformance {
  id: number;
  topic_id: number;
  conversation_id: number | null;
  message_index: number;
  copy_snapshot: string;
  view_count: number;
  share_count: number;
  like_count: number;
  comment_count: number;
  private_message_count: number;
  score_x10: number;
  weighted_score: number;
  qualified: boolean;
  knowledge_status: "not_qualified" | "pending_base" | "imported" | string;
  knowledge_base_id: number | null;
  knowledge_document_id: number | null;
  imported_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PerformanceMetricValues {
  view: number;
  share: number;
  like: number;
  comment: number;
  private_message: number;
}

export interface PerformanceFormula {
  weights: PerformanceMetricValues;
  thresholds: PerformanceMetricValues;
  total_score_threshold: number;
  auto_import_enabled: boolean;
}

export interface KnowledgeBaseSummary {
  id: number;
  name: string;
  description: string;
  status: string;
  revision: number;
  scope: "private" | "global";
  category: "general" | "enterprise" | "high_frequency_copy" | "compliance";
  is_default: boolean;
  inherited: boolean;
  availability_status: "empty" | "processing" | "ready" | "partially_ready" | "failed";
  is_selectable: boolean;
  document_count: number;
  ready_document_count: number;
  processing_document_count: number;
  failed_document_count: number;
  usable_fragment_count: number;
  total_chars: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentSummary {
  id: number;
  knowledge_base_id: number;
  title: string;
  source_type: "text" | "text_file" | "markdown_file" | "pdf_file" | string;
  source_label: string;
  status: string;
  error_message: string | null;
  char_count: number;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocument extends KnowledgeDocumentSummary {
  content: string;
}

export interface KnowledgeUsage {
  generation_id: string;
  status: "not_requested" | "completed" | "failed";
  generation_mode: "grounded" | "no_knowledge_selected" | "no_match";
  selected_base_count: number;
  selected_bases: Array<{ id: number; name: string }>;
  matched_document_count: number;
  matched_fragment_count: number;
  used_base_count: number;
  used_document_count: number;
  used_fragment_count: number;
  retrieval_mode: "matched" | "overview" | "none";
  fragments: Array<{
    chunk_id: number;
    knowledge_base_id: number;
    knowledge_base_name: string;
    document_id: number;
    document_title: string;
    chunk_index: number;
  }>;
}

export interface Topic {
  id: number;
  title: string;
  source: string;
  raw_input: string;
  status: string;
  candidates_json: TopicCandidate[];
  knowledge_base_ids_json: number[];
  knowledge_usage_json: KnowledgeUsage | Record<string, never>;
  performance: TopicPerformance | null;
  created_at: string;
  updated_at: string;
}

export interface ListResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type StageKey = "topic" | "script" | "video" | "publish" | "interaction";
export type StageState = "completed" | "current" | "waiting" | "blocked" | "skipped";

export interface RouteStage {
  key: StageKey;
  label: string;
  state: StageState;
  status_text: string;
}

export interface AttentionTask {
  id: string;
  title: string;
  stage: string;
  state: "current" | "waiting" | "blocked";
  status_text: string;
  route: string;
}

export interface WorkspaceSummary {
  route_stages: RouteStage[];
  attention_tasks: AttentionTask[];
  latest_topic: Topic | null;
  is_first_use: boolean;
}

export interface ScriptScene {
  index: number;
  duration: number;
  narration: string;
  visual_description: string;
  text_overlay: string;
}

export interface ScriptPlan {
  title: string;
  total_duration: number;
  target_platform: "douyin" | "kuaishou" | "wechat";
  scenes: ScriptScene[];
  bgm_suggestion: string;
  hashtags: string[];
}

export interface ScriptRecord {
  id: number;
  topic_id: number;
  conversation_id: number;
  title: string;
  content_json: ScriptPlan;
  total_duration: number;
  version: number;
  status: "draft" | "confirmed" | string;
  created_at: string;
}

export interface Conversation {
  id: number;
  topic_id: number;
  messages_json: ChatMessage[];
  current_script_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  generation_type?: "chat" | "script";
  created_at?: string;
  provider_mode?: "mock" | "live";
  generation_id?: string;
  knowledge_usage?: KnowledgeUsage;
}

export interface Capabilities {
  environment: string;
  task_mode: string;
  sms: CapabilityItem;
  llm: CapabilityItem;
  tts: CapabilityItem;
  stock: CapabilityItem;
  storage: CapabilityItem;
  ffmpeg: CapabilityItem;
  video: CapabilityItem & {
    default_provider: VideoProviderId;
    providers: VideoProviderCapability[];
    components: Record<string, boolean>;
  };
  platforms: Record<
    string,
    CapabilityItem & {
      auto_publish?: boolean;
      comments?: boolean;
      messages?: boolean;
    }
  >;
}

export interface CapabilityItem {
  provider?: string;
  mode: string;
  configured: boolean;
  missing?: string[];
}

export type VideoProviderId = "classic" | "seedance_2" | "gemini_omni" | "happyhorse";

export interface VideoProviderCapability {
  id: VideoProviderId;
  label: string;
  model: string;
  mode: "full_script" | "ai_clip";
  configured: boolean;
  state: "available" | "needs_configuration" | "reviewing" | "quota_insufficient";
  is_preview: boolean;
  availability: "available" | "needs_configuration";
  missing: string[];
  aspect_ratios: Array<"9:16" | "16:9">;
  durations: number[];
  requires_paid_confirmation: boolean;
  estimated_usd_per_second: number | null;
  note: string;
}

export interface VideoQuote {
  quote_id: string;
  provider: VideoProviderId;
  model: string;
  aspect_ratio: "9:16" | "16:9";
  duration: number;
  amount_minor: number | null;
  currency: "CNY" | "USD" | null;
  billing_note: string;
  balance_status: string;
  balance_note: string;
  expires_at: string;
  quote_token: string | null;
}

export interface VideoTask {
  id: number;
  script_id: number;
  status: string;
  progress: number;
  video_url: string | null;
  thumbnail_url: string | null;
  duration: number | null;
  error_msg: string | null;
  settings_json: {
    voice_type?: string;
    video_provider?: VideoProviderId;
    provider_model?: string;
    aspect_ratio?: "9:16" | "16:9";
    duration?: number | null;
    provider_state?: string;
  };
  retry_count: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface SocialAccount {
  id: number;
  platform: "douyin" | "kuaishou" | "wechat";
  platform_uid: string;
  platform_nickname: string;
  platform_avatar: string | null;
  scope: string;
  metadata_json: Record<string, unknown>;
  status: string;
  token_expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PublishRecord {
  id: number;
  video_task_id: number;
  social_account_id: number | null;
  platform: "douyin" | "kuaishou" | "wechat";
  title: string;
  hashtags: string;
  status: string;
  platform_video_id: string | null;
  platform_video_url: string | null;
  scheduled_at: string | null;
  published_at: string | null;
  error_msg: string | null;
  retry_count: number;
  metrics_json: Record<string, number | boolean | string>;
  manual_handoff_json: {
    video_url?: string;
    thumbnail_url?: string;
    title?: string;
    hashtags?: string;
    instructions?: string;
  };
  created_at: string;
}

export interface CommentRecord {
  id: number;
  publish_record_id: number;
  platform: string;
  platform_comment_id: string;
  platform_user_id: string;
  platform_user_name: string;
  platform_user_avatar: string | null;
  content: string;
  reply_status: string;
  reply_content: string | null;
  sentiment: string;
  created_at: string;
  synced_at: string;
}

export interface MessageThread {
  platform: string;
  social_account_id: number;
  platform_user_id: string;
  platform_user_name: string;
  unread_count: number;
  last_message: string;
  last_message_at: string;
}

export interface DirectMessage {
  id: number;
  social_account_id: number;
  platform: string;
  platform_user_id: string;
  platform_user_name: string;
  direction: "incoming" | "outgoing";
  content: string;
  is_read: boolean;
  created_at: string;
}

export interface DashboardOverview {
  range: "today" | "7d" | "30d";
  videos_total: number;
  publishes_total: number;
  views_total: number;
  interactions_total: number;
  pending_comments: number;
  monthly_quota: number;
  used_quota: number;
  data_mode: "live" | "empty";
}

export interface PlatformStats {
  items: Array<{
    platform: string;
    publishes: number;
    views: number;
    interactions: number;
  }>;
  data_mode: "live" | "empty";
}

export interface UsageSummary {
  items: Array<{ type: string; count: number; cost_tokens: number }>;
  monthly_quota: number;
  used_quota: number;
}

import { FamilyRole, IngredientCertainty, RecipeStatus } from '@/types';

export type InvitationStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'ACCEPTED'
  | 'REVOKED'
  | 'EXPIRED';

export interface ApiUser {
  user_id: string;
  name: string;
  email: string;
  preferred_language: string;
  created_at: string;
  updated_at: string;
}

export interface ApiFamily {
  family_id: string;
  family_name: string;
  require_owner_approval: boolean;
  owner_id: string;
  created_at: string;
}

export interface ApiFamilyMembership {
  membership_id: string;
  family_id: string;
  user_id: string;
  role: FamilyRole;
  relation: string | null;
  joined_at: string;
}

export interface ApiFamilyMemberDetail extends ApiFamilyMembership {
  user_name: string;
  user_email: string;
}

export interface ApiInvitation {
  invitation_id: string;
  family_id: string;
  expires_at: string;
  max_uses: number;
  uses_count: number;
  status: InvitationStatus;
  created_by: string;
  created_at: string;
}

export interface ApiInvitationCreated extends ApiInvitation {
  invitation_code: string;
  invitation_token: string;
}

export interface ApiInvitationValidateResponse {
  valid: boolean;
  can_accept: boolean;
  invitation_id: string | null;
  family_id: string;
  family_name: string | null;
  status: InvitationStatus | null;
  requires_owner_approval: boolean;
  expires_at: string | null;
  remaining_uses: number;
  reason: string | null;
}

export interface DevBootstrapResponse {
  user: ApiUser;
  families: ApiFamily[];
  auth_mode: string;
  dev_auth_header: string;
}

export interface AuthMeResponse {
  user: ApiUser;
  auth_mode: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  auth_mode: string;
  user: ApiUser;
}

export interface LocalRegisterPayload {
  name: string;
  email: string;
  password: string;
  preferred_language?: string;
}

export interface LocalLoginPayload {
  email: string;
  password: string;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
}

export interface ApiUserUpdatePayload {
  name?: string;
  preferred_language?: string;
}

export type AudioUploadStatus = 'PENDING' | 'CONFIRMED' | 'FAILED';

export interface AudioUploadUrlRequest {
  family_id: string;
  recipe_id?: string;
  filename: string;
  content_type: string;
  size_bytes: number;
}

export interface AudioUploadUrlResponse {
  audio_id: string;
  upload_url: string;
  method: string;
  required_headers: Record<string, string>;
  expires_in_seconds: number;
  status: AudioUploadStatus;
}

export interface AudioConfirmRequest {
  audio_id: string;
  recipe_id?: string;
}

export interface AudioRecordingResponse {
  audio_id: string;
  family_id: string;
  uploader_id: string;
  recipe_id: string | null;
  original_filename: string;
  content_type: string;
  declared_size_bytes: number;
  verified_size_bytes: number | null;
  status: AudioUploadStatus;
  created_at: string;
  confirmed_at: string | null;
}

export interface AudioPlaybackUrlResponse {
  audio_id: string;
  playback_url: string;
  expires_in_seconds: number;
  content_type: string;
}

export type TranscriptionStatus = 'PENDING' | 'IN_PROGRESS' | 'COMPLETED' | 'FAILED';

export type TranscribeLanguageCode = 'hi-IN' | 'en-IN' | 'en-US' | 'en-GB';

export interface AudioTranscribeRequest {
  language_code: TranscribeLanguageCode;
}

export interface TranscriptionJobResponse {
  job_id: string;
  audio_id: string;
  recipe_id: string | null;
  status: TranscriptionStatus;
  language_code: string;
  detected_language: string | null;
  transcript_text: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface AskDadiHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface AskDadiRequest {
  question: string;
  conversation_history: AskDadiHistoryMessage[];
}

export interface AskDadiRecipeRef {
  recipe_id: string;
  family_id: string;
  title: string;
  category: string | null;
  preparation_time: string | null;
  contributor_name: string | null;
  original_language: string;
  status: RecipeStatus;
}

export interface AskDadiSourceExcerpt {
  recipe_id: string;
  recipe_title: string | null;
  excerpt: string;
}

export interface AskDadiResponse {
  answer: string;
  grounded: boolean;
  fallback_used: boolean;
  referenced_recipes: AskDadiRecipeRef[];
  source_excerpts: AskDadiSourceExcerpt[];
  model_id: string | null;
  provider?: string | null;
}

export type ExtractionStatus = 'PENDING' | 'IN_PROGRESS' | 'COMPLETED' | 'FAILED';

export interface ExtractedIngredient {
  name: string;
  quantity: string | null;
  original_phrase: string;
  certainty: IngredientCertainty;
}

export interface ExtractedInstruction {
  step_number: number;
  instruction: string;
}

export interface ExtractedRecipePayload {
  title: string;
  description: string | null;
  family_story: string | null;
  category: string | null;
  preparation_time: string | null;
  cooking_time: string | null;
  servings: number | null;
  ingredients: ExtractedIngredient[];
  instructions: ExtractedInstruction[];
  cooking_tips: string[];
}

export interface RecipeExtractionJobResponse {
  extraction_id: string;
  audio_id: string;
  transcription_job_id: string;
  recipe_id: string | null;
  model_id: string;
  status: ExtractionStatus;
  structured_recipe: ExtractedRecipePayload | null;
  requires_human_review: boolean;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface AskDadiHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface AskDadiRequest {
  question: string;
  conversation_history: AskDadiHistoryMessage[];
}

export interface AskDadiRecipeRef {
  recipe_id: string;
  family_id: string;
  title: string;
  category: string | null;
  preparation_time: string | null;
  contributor_name: string | null;
  original_language: string;
  status: RecipeStatus;
}

export interface AskDadiSourceExcerpt {
  recipe_id: string;
  recipe_title: string | null;
  excerpt: string;
}

export interface AskDadiResponse {
  answer: string;
  grounded: boolean;
  fallback_used: boolean;
  referenced_recipes: AskDadiRecipeRef[];
  source_excerpts: AskDadiSourceExcerpt[];
  model_id: string | null;
  provider?: string | null;
}

export interface ApiIngredientInput {
  name: string;
  quantity: string;
  original_phrase: string;
  certainty: IngredientCertainty;
  display_order: number;
}

export interface ApiIngredient extends ApiIngredientInput {
  ingredient_id: string;
  recipe_id: string;
}

export interface ApiInstructionInput {
  step_number: number;
  instruction: string;
}

export interface ApiInstruction extends ApiInstructionInput {
  instruction_id: string;
  recipe_id: string;
}

export interface ApiRecipe {
  recipe_id: string;
  family_id: string;
  contributor_id: string;
  contributor_name: string | null;
  title: string;
  description: string | null;
  category: string | null;
  preparation_time: string | null;
  servings: number | null;
  original_language: string;
  original_transcript: string | null;
  audio_reference: string | null;
  family_story: string | null;
  status: RecipeStatus;
  transfer_status?: RecipeTransferStatus;
  created_at: string;
  updated_at: string;
  ingredients: ApiIngredient[];
  instructions: ApiInstruction[];
}

export interface ApiRecipeListResponse {
  items: ApiRecipe[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiRecipeCreatePayload {
  family_id: string;
  title: string;
  description?: string | null;
  category?: string | null;
  preparation_time?: string | null;
  servings?: number | null;
  original_language?: string;
  original_transcript?: string | null;
  family_story?: string | null;
  ingredients: ApiIngredientInput[];
  instructions: ApiInstructionInput[];
}

export interface ApiRecipeUpdatePayload {
  title?: string;
  description?: string | null;
  category?: string | null;
  preparation_time?: string | null;
  servings?: number | null;
  original_language?: string;
  family_story?: string | null;
  ingredients?: ApiIngredientInput[];
  instructions?: ApiInstructionInput[];
}

export interface ApiRecipeTransitionPayload {
  target_status: RecipeStatus;
}

export interface DirectAudioRecipeExtractionResponse {
  model_id: string;
  language_hint: string;
  original_transcript: string | null;
  structured_recipe: ExtractedRecipePayload;
  requires_human_review: boolean;
}

export type RecipeTransferStatus = 'preserved' | 'recreated' | 'family_verified';

export type KnowledgeProvenance =
  | 'contributor_statement'
  | 'measured_observation'
  | 'family_confirmed'
  | 'ai_inference'
  | 'manually_entered';

export type VerificationStatus = 'unreviewed' | 'confirmed' | 'rejected';

export type SensoryType =
  | 'colour'
  | 'aroma'
  | 'texture'
  | 'consistency'
  | 'sound'
  | 'visual_cue'
  | 'other';

export type QuestionStatus = 'pending' | 'answered' | 'declined' | 'unknown' | 'dismissed';

export type CookingEventType =
  | 'correction'
  | 'observation'
  | 'failure'
  | 'tip'
  | 'successful_recreation'
  | 'other';

export type ReviewStatus = 'pending' | 'approved' | 'rejected';

export interface ApiCalibration {
  calibration_id: string;
  contributor_id: string;
  contributor_name: string | null;
  family_id: string;
  recipe_id: string | null;
  instruction_id: string | null;
  measurement_name: string;
  original_expression: string;
  unit: string;
  observed_measurements: number[];
  observed_minimum: number;
  observed_maximum: number;
  observed_average: number;
  sample_count: number;
  measurement_context: string | null;
  evidence_reference: string | null;
  provenance: KnowledgeProvenance;
  verification_status: VerificationStatus;
  verified_by: string | null;
  disclaimer: string;
  created_at: string;
  updated_at: string;
}

export interface ApiSensoryObservation {
  observation_id: string;
  recipe_id: string;
  family_id: string;
  instruction_id: string | null;
  contributor_id: string;
  contributor_name: string | null;
  sensory_type: SensoryType;
  original_expression: string;
  contributor_explanation: string | null;
  observable_description: string | null;
  audio_reference: string | null;
  provenance: KnowledgeProvenance;
  verification_status: VerificationStatus;
  created_at: string;
}

export interface ApiCookingEvent {
  event_id: string;
  recipe_id: string;
  family_id: string;
  instruction_id: string | null;
  contributor_id: string;
  contributor_name: string | null;
  event_type: CookingEventType;
  description: string;
  original_statement: string | null;
  audio_reference: string | null;
  audio_start_seconds: number | null;
  audio_end_seconds: number | null;
  source_type: KnowledgeProvenance;
  verification_status: VerificationStatus;
  created_at: string;
}

export interface ApiKnowledgeQuestion {
  question_id: string;
  recipe_id: string;
  family_id: string;
  instruction_id: string | null;
  question: string;
  reason_for_question: string | null;
  knowledge_category: string;
  status: QuestionStatus;
  contributor_id: string | null;
  response_text: string | null;
  response_audio_reference: string | null;
  provenance: KnowledgeProvenance;
  created_at: string;
  resolved_at: string | null;
}

export interface ApiKnowledgeAnalysisResponse {
  recipe_id: string;
  generated_count: number;
  skipped_duplicates_count: number;
  analysis_source: string;
  questions: ApiKnowledgeQuestion[];
  suggested_calibrations: string[];
  suggested_sensory_cues: string[];
}

export interface ApiDebuggingFinding {
  finding_id: string;
  cookback_attempt_id: string;
  instruction_id: string | null;
  deviation_type: string;
  expected_instruction: string | null;
  reported_action: string | null;
  possible_explanation: string;
  supporting_event_id: string | null;
  supporting_event_audio_reference: string | null;
  supporting_event_statement: string | null;
  evidence_level: string;
  verification_status: VerificationStatus;
  created_at: string;
}

export interface ApiCookbackAttempt {
  attempt_id: string;
  recipe_id: string;
  cook_id: string;
  cook_name: string | null;
  family_id: string;
  equipment_context: string | null;
  ingredients_used: string[];
  actual_quantities: Record<string, string>;
  actual_steps: string[];
  observed_outcome: string;
  difficulty_notes: string | null;
  evidence_reference: string | null;
  debugging_summary: string | null;
  has_sufficient_evidence: boolean;
  follow_up_questions: string[];
  debug_source: string | null;
  findings: ApiDebuggingFinding[];
  reviewer_id: string | null;
  reviewer_name: string | null;
  review_status: ReviewStatus;
  review_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiAdaptationRecord {
  adaptation_id: string;
  recipe_id: string;
  family_id: string;
  source_context: string;
  target_context: string;
  adaptation_instructions: string;
  preserved_sensory_cues: string[];
  source_type: KnowledgeProvenance;
  verification_status: VerificationStatus;
  created_by: string;
  created_at: string;
}

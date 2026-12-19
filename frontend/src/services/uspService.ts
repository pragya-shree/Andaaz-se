import { apiClient } from '@/services/api';
import {
  ApiAdaptationRecord,
  ApiCalibration,
  ApiCookbackAttempt,
  ApiCookingEvent,
  ApiKnowledgeAnalysisResponse,
  ApiKnowledgeQuestion,
  ApiSensoryObservation,
  CookingEventType,
  ReviewStatus,
  SensoryType,
  VerificationStatus,
} from '@/types/api';

// USP 1: Andaaz Calibration Engine, Sensory Observations & Cooking Events
export function listRecipeCalibrations(recipeId: string): Promise<ApiCalibration[]> {
  return apiClient.get<ApiCalibration[]>(`/recipes/${recipeId}/calibrations`);
}

export function createCalibration(
  recipeId: string,
  payload: {
    measurement_name: string;
    original_expression: string;
    unit: string;
    initial_measurement: number;
    instruction_id?: string | null;
    measurement_context?: string | null;
    evidence_reference?: string | null;
  }
): Promise<ApiCalibration> {
  return apiClient.post<ApiCalibration>(`/recipes/${recipeId}/calibrations`, payload);
}

export function addCalibrationSample(
  calibrationId: string,
  payload: {
    value: number;
    measurement_context?: string | null;
    evidence_reference?: string | null;
  }
): Promise<ApiCalibration> {
  return apiClient.post<ApiCalibration>(
    `/calibrations/${calibrationId}/measurements`,
    payload
  );
}

export function verifyCalibration(
  calibrationId: string,
  verification_status: VerificationStatus
): Promise<ApiCalibration> {
  return apiClient.post<ApiCalibration>(`/calibrations/${calibrationId}/verify`, {
    verification_status,
  });
}

export function listSensoryObservations(
  recipeId: string
): Promise<ApiSensoryObservation[]> {
  return apiClient.get<ApiSensoryObservation[]>(
    `/recipes/${recipeId}/sensory-observations`
  );
}

export function createSensoryObservation(
  recipeId: string,
  payload: {
    instruction_id?: string | null;
    sensory_type: SensoryType;
    original_expression: string;
    contributor_explanation?: string | null;
    observable_description?: string | null;
    audio_reference?: string | null;
  }
): Promise<ApiSensoryObservation> {
  return apiClient.post<ApiSensoryObservation>(
    `/recipes/${recipeId}/sensory-observations`,
    payload
  );
}

export function listCookingEvents(recipeId: string): Promise<ApiCookingEvent[]> {
  return apiClient.get<ApiCookingEvent[]>(`/recipes/${recipeId}/cooking-events`);
}

export function createCookingEvent(
  recipeId: string,
  payload: {
    instruction_id?: string | null;
    event_type: CookingEventType;
    description: string;
    original_statement?: string | null;
    audio_reference?: string | null;
  }
): Promise<ApiCookingEvent> {
  return apiClient.post<ApiCookingEvent>(`/recipes/${recipeId}/cooking-events`, payload);
}

// USP 2: Missing Memory Detector
export function analyzeRecipeKnowledge(
  recipeId: string
): Promise<ApiKnowledgeAnalysisResponse> {
  return apiClient.post<ApiKnowledgeAnalysisResponse>(
    `/recipes/${recipeId}/knowledge-analysis`,
    {}
  );
}

export function listKnowledgeQuestions(
  recipeId: string
): Promise<ApiKnowledgeQuestion[]> {
  return apiClient.get<ApiKnowledgeQuestion[]>(
    `/recipes/${recipeId}/knowledge-questions`
  );
}

export function answerKnowledgeQuestion(
  questionId: string,
  payload: {
    response_text?: string | null;
    response_audio_reference?: string | null;
    mark_unknown?: boolean;
  }
): Promise<ApiKnowledgeQuestion> {
  return apiClient.post<ApiKnowledgeQuestion>(
    `/knowledge-questions/${questionId}/answer`,
    payload
  );
}

export function declineKnowledgeQuestion(
  questionId: string,
  reason?: string
): Promise<ApiKnowledgeQuestion> {
  return apiClient.post<ApiKnowledgeQuestion>(
    `/knowledge-questions/${questionId}/decline`,
    { reason: reason || null }
  );
}

// USP 3: Recipe Debugger & Context Adaptations
export function listCookbackAttempts(recipeId: string): Promise<ApiCookbackAttempt[]> {
  return apiClient.get<ApiCookbackAttempt[]>(`/recipes/${recipeId}/cookback`);
}

export function createCookbackAttempt(
  recipeId: string,
  payload: {
    equipment_context?: string | null;
    ingredients_used: string[];
    actual_quantities: Record<string, string>;
    actual_steps: string[];
    observed_outcome: string;
    difficulty_notes?: string | null;
  }
): Promise<ApiCookbackAttempt> {
  return apiClient.post<ApiCookbackAttempt>(`/recipes/${recipeId}/cookback`, payload);
}

export function debugCookbackAttempt(attemptId: string): Promise<ApiCookbackAttempt> {
  return apiClient.post<ApiCookbackAttempt>(`/cookback/${attemptId}/debug`, {});
}

export function reviewCookbackAttempt(
  attemptId: string,
  payload: {
    review_status: Extract<ReviewStatus, 'approved' | 'rejected'>;
    review_notes?: string | null;
  }
): Promise<ApiCookbackAttempt> {
  return apiClient.post<ApiCookbackAttempt>(`/cookback/${attemptId}/review`, payload);
}

export function listRecipeAdaptations(recipeId: string): Promise<ApiAdaptationRecord[]> {
  return apiClient.get<ApiAdaptationRecord[]>(`/recipes/${recipeId}/adaptations`);
}

export function createRecipeAdaptation(
  recipeId: string,
  payload: {
    source_context: string;
    target_context: string;
    adaptation_instructions?: string | null;
    use_ai?: boolean;
  }
): Promise<ApiAdaptationRecord> {
  return apiClient.post<ApiAdaptationRecord>(
    `/recipes/${recipeId}/adaptations`,
    payload
  );
}

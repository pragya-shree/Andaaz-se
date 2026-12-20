import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RecipeDetailsPage } from '@/pages/RecipeDetailsPage';
import * as devAuth from '@/services/devAuth';
import * as recipeService from '@/services/recipeService';
import * as uspService from '@/services/uspService';
import { ApiFamily, ApiRecipe, ApiUser } from '@/types/api';

vi.mock('@/services/recipeService', () => ({
  getRecipe: vi.fn(),
}));

vi.mock('@/services/uspService', () => ({
  listRecipeCalibrations: vi.fn(),
  createCalibration: vi.fn(),
  addCalibrationSample: vi.fn(),
  verifyCalibration: vi.fn(),
  listSensoryObservations: vi.fn(),
  createSensoryObservation: vi.fn(),
  listCookingEvents: vi.fn(),
  createCookingEvent: vi.fn(),
  analyzeRecipeKnowledge: vi.fn(),
  listKnowledgeQuestions: vi.fn(),
  answerKnowledgeQuestion: vi.fn(),
  declineKnowledgeQuestion: vi.fn(),
  listCookbackAttempts: vi.fn(),
  createCookbackAttempt: vi.fn(),
  debugCookbackAttempt: vi.fn(),
  reviewCookbackAttempt: vi.fn(),
  listRecipeAdaptations: vi.fn(),
  createRecipeAdaptation: vi.fn(),
}));

const MOCK_RECIPE: ApiRecipe = {
  recipe_id: 'rec-kheer-1',
  family_id: 'fam-1',
  contributor_id: 'user-dadi',
  contributor_name: 'Kamla Dadi',
  title: "Dadi's Chawal Ki Kheer",
  description: 'Slow-simmered family kheer',
  category: 'Dessert',
  preparation_time: '45 mins',
  servings: 4,
  original_language: 'Hinglish',
  original_transcript: 'Ek mutthi chawal dheemi aanch par pakao.',
  audio_reference: null,
  family_story: 'Made every Sharad Purnima',
  status: 'PUBLISHED',
  transfer_status: 'preserved',
  created_at: '2026-12-19T00:00:00Z',
  updated_at: '2026-12-19T00:00:00Z',
  ingredients: [
    {
      ingredient_id: 'ing-1',
      recipe_id: 'rec-kheer-1',
      name: 'Basmati Rice',
      quantity: 'Not specified',
      original_phrase: 'Ek mutthi chawal',
      certainty: 'EXPLICIT',
      display_order: 0,
    },
  ],
  instructions: [
    {
      instruction_id: 'inst-1',
      recipe_id: 'rec-kheer-1',
      step_number: 1,
      instruction: 'Doodh aadha rehne tak pakao.',
    },
  ],
};

const MOCK_SESSION_USER: ApiUser = {
  user_id: 'user-dadi',
  name: 'Kamla Dadi',
  email: 'kamla.dadi@example.com',
  preferred_language: 'Hinglish',
  created_at: '2026-12-19T00:00:00Z',
  updated_at: '2026-12-19T00:00:00Z',
};

const MOCK_SESSION_FAMILY: ApiFamily = {
  family_id: 'fam-1',
  family_name: 'Mehta Parivaar Kitchen',
  require_owner_approval: true,
  owner_id: 'user-dadi',
  created_at: '2026-12-19T00:00:00Z',
};

describe('Three USP Workflows in RecipeDetailsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(devAuth, 'withDevSession').mockImplementation((fn) =>
      fn({ user: MOCK_SESSION_USER, families: [MOCK_SESSION_FAMILY] })
    );
    vi.mocked(recipeService.getRecipe).mockResolvedValue(MOCK_RECIPE);
    vi.mocked(uspService.listRecipeCalibrations).mockResolvedValue([
      {
        calibration_id: 'cal-1',
        contributor_id: 'user-dadi',
        contributor_name: 'Kamla Dadi',
        family_id: 'fam-1',
        recipe_id: 'rec-kheer-1',
        instruction_id: null,
        measurement_name: 'mutthi',
        original_expression: 'Ek mutthi chawal',
        unit: 'grams',
        observed_measurements: [42, 44, 46],
        observed_minimum: 42,
        observed_maximum: 46,
        observed_average: 44,
        sample_count: 3,
        measurement_context: 'Right hand handful',
        evidence_reference: null,
        provenance: 'measured_observation',
        verification_status: 'unreviewed',
        verified_by: null,
        disclaimer: 'Personal observed range for this contributor only — never a universal unit conversion.',
        created_at: '2026-12-19T00:00:00Z',
        updated_at: '2026-12-19T00:00:00Z',
      },
    ]);
    vi.mocked(uspService.listSensoryObservations).mockResolvedValue([]);
    vi.mocked(uspService.listCookingEvents).mockResolvedValue([]);
    vi.mocked(uspService.listKnowledgeQuestions).mockResolvedValue([]);
    vi.mocked(uspService.listCookbackAttempts).mockResolvedValue([]);
    vi.mocked(uspService.listRecipeAdaptations).mockResolvedValue([]);
  });

  it('switches across Andaaz Calibration, Missing Memory Detector, and Recipe Debugger tabs', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/recipes/rec-kheer-1']}>
        <Routes>
          <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Dadi's Chawal Ki Kheer")).toBeInTheDocument();
    });
    expect(screen.getByText('Preserved')).toBeInTheDocument();

    // Tab 1: Andaaz Calibration
    await user.click(screen.getByRole('tab', { name: 'Andaaz Calibration' }));
    await waitFor(() => {
      expect(screen.getByText(/42 – 46 grams/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/3 sample\(s\)/i)).toBeInTheDocument();

    // Tab 2: Missing Memory Detector
    vi.mocked(uspService.analyzeRecipeKnowledge).mockResolvedValueOnce({
      recipe_id: 'rec-kheer-1',
      generated_count: 1,
      skipped_duplicates_count: 0,
      analysis_source: 'heuristic_fallback',
      suggested_calibrations: [],
      suggested_sensory_cues: [],
      questions: [
        {
          question_id: 'q-1',
          recipe_id: 'rec-kheer-1',
          family_id: 'fam-1',
          instruction_id: null,
          question: 'How do you know the milk has reduced enough?',
          reason_for_question: 'Lacks visual cue.',
          knowledge_category: 'sensory_cue',
          status: 'pending',
          contributor_id: null,
          response_text: null,
          response_audio_reference: null,
          provenance: 'ai_inference',
          created_at: '2026-12-19T00:00:00Z',
          resolved_at: null,
        },
      ],
    });
    await user.click(screen.getByRole('tab', { name: 'Missing Memory Detector' }));
    await user.click(screen.getByRole('button', { name: /Detect Missing Knowledge/i }));
    await waitFor(() => {
      expect(
        screen.getByText('How do you know the milk has reduced enough?')
      ).toBeInTheDocument();
    });

    // Tab 3: Recipe Debugger
    await user.click(screen.getByRole('tab', { name: 'Recipe Debugger' }));
    await waitFor(() => {
      expect(
        screen.getByText(/Recipe Debugger & Cook-Back Log/i)
      ).toBeInTheDocument();
    });
  });
});

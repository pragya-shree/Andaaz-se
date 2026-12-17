import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AudioTranscriptionPanel } from '@/components/AudioTranscriptionPanel';
import { RecipeEditorPage } from '@/pages/RecipeEditorPage';
import { ApiError } from '@/services/api';
import * as audioService from '@/services/audioService';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as recipeService from '@/services/recipeService';
import {
  ApiFamily,
  ApiFamilyMembership,
  ApiRecipe,
  DevBootstrapResponse,
  RecipeExtractionJobResponse,
  TranscriptionJobResponse,
} from '@/types/api';

vi.mock('@/services/devAuth', async () => {
  const actual = await vi.importActual<typeof import('@/services/devAuth')>(
    '@/services/devAuth'
  );
  return {
    ...actual,
    bootstrapDevSession: vi.fn(),
    withDevSession: vi.fn(),
  };
});

vi.mock('@/services/familyService', () => ({
  listFamilies: vi.fn(),
  getMyMembership: vi.fn(),
}));

vi.mock('@/services/recipeService', () => ({
  createRecipe: vi.fn(),
  listRecipes: vi.fn(),
  getRecipe: vi.fn(),
  updateRecipe: vi.fn(),
  transitionRecipeStatus: vi.fn(),
  deleteRecipe: vi.fn(),
}));

vi.mock('@/services/audioService', () => ({
  startAudioTranscription: vi.fn(),
  getAudioTranscription: vi.fn(),
  extractRecipeFromAudio: vi.fn(),
  getAudioExtraction: vi.fn(),
}));

const MOCK_USER = {
  user_id: 'user-owner-1',
  name: 'Kamla Mehta (Dadi)',
  email: 'kamla.mehta@example.com',
  preferred_language: 'Hindi',
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:00:00Z',
};

const MOCK_FAMILY: ApiFamily = {
  family_id: 'fam-1',
  family_name: 'Mehta Parivaar Kitchen',
  require_owner_approval: true,
  owner_id: 'user-owner-1',
  created_at: '2026-12-17T00:00:00Z',
};

const MOCK_BOOT: DevBootstrapResponse = {
  user: MOCK_USER,
  families: [MOCK_FAMILY],
  auth_mode: 'development-header',
  dev_auth_header: 'X-Dev-User-Id',
};

const OWNER_MEMBERSHIP: ApiFamilyMembership = {
  membership_id: 'mem-1',
  family_id: 'fam-1',
  user_id: 'user-owner-1',
  role: 'OWNER',
  relation: 'Grandmother',
  joined_at: '2026-12-17T00:00:00Z',
};

const COMPLETED_TRANSCRIPTION: TranscriptionJobResponse = {
  job_id: 'job-1',
  audio_id: 'aud-1',
  recipe_id: 'rec-draft-1',
  status: 'COMPLETED',
  language_code: 'hi-IN',
  detected_language: 'hi-IN',
  transcript_text: 'Ek katori dal aur thoda sa haldi, andaaz se namak daalna.',
  error_message: null,
  created_at: '2026-12-17T00:00:00Z',
  started_at: '2026-12-17T00:00:00Z',
  completed_at: '2026-12-17T00:01:00Z',
  updated_at: '2026-12-17T00:01:00Z',
};

const COMPLETED_EXTRACTION: RecipeExtractionJobResponse = {
  extraction_id: 'ext-1',
  audio_id: 'aud-1',
  transcription_job_id: 'job-1',
  recipe_id: 'rec-draft-1',
  model_id: 'anthropic.claude-3-5-sonnet-20241022-v2:0',
  status: 'COMPLETED',
  structured_recipe: {
    title: "Dadi's Kali Dal",
    description: 'Traditional slow-simmered urad dal.',
    family_story: null,
    category: 'Curries & Dal',
    preparation_time: null,
    cooking_time: null,
    servings: null,
    ingredients: [
      {
        name: 'Black Urad Dal',
        quantity: '1 katori',
        original_phrase: 'ek katori dal',
        certainty: 'EXPLICIT',
      },
      {
        name: 'Turmeric',
        quantity: 'thoda sa',
        original_phrase: 'thoda sa haldi',
        certainty: 'INFERRED',
      },
      {
        name: 'Salt',
        quantity: null,
        original_phrase: 'andaaz se namak',
        certainty: 'UNKNOWN',
      },
    ],
    instructions: [
      { step_number: 1, instruction: 'Simmer slowly with turmeric and salt.' },
    ],
    cooking_tips: ['Simmer gently until creamy.'],
  },
  requires_human_review: true,
  error_message: null,
  created_at: '2026-12-17T00:02:00Z',
  started_at: '2026-12-17T00:02:00Z',
  completed_at: '2026-12-17T00:02:05Z',
  updated_at: '2026-12-17T00:02:05Z',
};

const AI_DRAFT_RECIPE: ApiRecipe = {
  recipe_id: 'rec-draft-1',
  family_id: 'fam-1',
  contributor_id: 'user-owner-1',
  contributor_name: 'Kamla Mehta (Dadi)',
  title: "Dadi's Kali Dal",
  description: 'Traditional slow-simmered urad dal.',
  category: 'Curries & Dal',
  preparation_time: null,
  servings: null,
  original_language: 'Hindi',
  original_transcript: COMPLETED_TRANSCRIPTION.transcript_text,
  audio_reference: 'audio://aud-1',
  family_story: null,
  status: 'DRAFT',
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:02:05Z',
  ingredients: [
    {
      ingredient_id: 'ing-1',
      recipe_id: 'rec-draft-1',
      name: 'Black Urad Dal',
      quantity: '1 katori',
      original_phrase: 'ek katori dal',
      certainty: 'EXPLICIT',
      display_order: 0,
    },
    {
      ingredient_id: 'ing-2',
      recipe_id: 'rec-draft-1',
      name: 'Turmeric',
      quantity: 'thoda sa',
      original_phrase: 'thoda sa haldi',
      certainty: 'INFERRED',
      display_order: 1,
    },
    {
      ingredient_id: 'ing-3',
      recipe_id: 'rec-draft-1',
      name: 'Salt',
      quantity: 'Not specified in transcript',
      original_phrase: 'andaaz se namak',
      certainty: 'UNKNOWN',
      display_order: 2,
    },
  ],
  instructions: [
    {
      instruction_id: 'step-1',
      recipe_id: 'rec-draft-1',
      step_number: 1,
      instruction: 'Simmer slowly with turmeric and salt.',
    },
  ],
};

describe('Bedrock Recipe Extraction Frontend Workflow', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(devAuth.withDevSession).mockImplementation(async (action) =>
      action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    );
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(OWNER_MEMBERSHIP);
  });

  it('starts recipe extraction from completed transcript, shows progress, certainty badges, and draft editor link', async () => {
    const user = userEvent.setup();
    vi.mocked(audioService.getAudioTranscription).mockResolvedValue(COMPLETED_TRANSCRIPTION);
    vi.mocked(audioService.getAudioExtraction).mockRejectedValueOnce(
      new ApiError('Not found', 404)
    );

    let resolveExtraction!: (value: RecipeExtractionJobResponse) => void;
    vi.mocked(audioService.extractRecipeFromAudio).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveExtraction = resolve;
        })
    );

    render(
      <MemoryRouter>
        <AudioTranscriptionPanel audioId="aud-1" defaultSpokenLanguage="Hindi" />
      </MemoryRouter>
    );

    const extractButton = await screen.findByRole('button', {
      name: /generate recipe from transcript/i,
    });
    await user.click(extractButton);

    expect(
      await screen.findByText(/extracting recipe draft from transcript via amazon bedrock/i)
    ).toBeInTheDocument();

    resolveExtraction(COMPLETED_EXTRACTION);

    expect(
      await screen.findByText(/ai-generated draft — requires human review before publishing/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/original phrase: “thoda sa haldi”/i)).toBeInTheDocument();
    expect(screen.getByText(/original phrase: “andaaz se namak”/i)).toBeInTheDocument();
    expect(screen.getByText('EXPLICIT')).toBeInTheDocument();
    expect(screen.getByText('INFERRED')).toBeInTheDocument();
    expect(screen.getByText('UNKNOWN')).toBeInTheDocument();

    const editorLink = screen.getByRole('link', { name: /review & edit draft/i });
    expect(editorLink).toHaveAttribute('href', '/recipes/rec-draft-1/edit');
  });

  it('handles Bedrock extraction error and allows retrying cleanly', async () => {
    const user = userEvent.setup();
    vi.mocked(audioService.getAudioTranscription).mockResolvedValue(COMPLETED_TRANSCRIPTION);
    vi.mocked(audioService.getAudioExtraction).mockRejectedValueOnce(
      new ApiError('Not found', 404)
    );
    vi.mocked(audioService.extractRecipeFromAudio)
      .mockRejectedValueOnce(new ApiError('Bedrock is not configured.', 503))
      .mockResolvedValueOnce(COMPLETED_EXTRACTION);

    render(
      <MemoryRouter>
        <AudioTranscriptionPanel audioId="aud-1" defaultSpokenLanguage="Hindi" />
      </MemoryRouter>
    );

    await user.click(
      await screen.findByRole('button', { name: /generate recipe from transcript/i })
    );

    expect(
      await screen.findByText(/amazon bedrock recipe extraction is not configured/i)
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: /retry recipe extraction/i })
    );

    expect(
      await screen.findByText(/ai-generated draft — requires human review before publishing/i)
    ).toBeInTheDocument();
    expect(audioService.extractRecipeFromAudio).toHaveBeenCalledTimes(2);
  });

  it('opens extracted draft in RecipeEditorPage and requires human review confirmation before publishing', async () => {
    const user = userEvent.setup();
    vi.mocked(recipeService.getRecipe).mockResolvedValue(AI_DRAFT_RECIPE);
    vi.mocked(audioService.getAudioExtraction).mockResolvedValue(COMPLETED_EXTRACTION);
    vi.mocked(recipeService.updateRecipe).mockResolvedValue(AI_DRAFT_RECIPE);
    vi.mocked(recipeService.transitionRecipeStatus).mockResolvedValue({
      ...AI_DRAFT_RECIPE,
      status: 'PUBLISHED',
    });

    render(
      <MemoryRouter initialEntries={['/recipes/rec-draft-1/edit']}>
        <Routes>
          <Route path="/recipes/:recipeId/edit" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/ai-extracted draft — manual family review required before approval/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/2 ingredient\(s\) are currently marked inferred or unknown/i)
    ).toBeInTheDocument();
    expect(screen.getByText('Simmer gently until creamy.')).toBeInTheDocument();

    const publishButtons = screen.getAllByRole('button', { name: /^publish$/i });
    const approveButton = screen.getByRole('button', { name: /^approve$/i });
    expect(approveButton).toBeDisabled();
    publishButtons.forEach((btn) => expect(btn).toBeDisabled());

    const reviewCheckbox = screen.getByRole('checkbox', {
      name: /i have manually reviewed the ai-extracted ingredients/i,
    });
    await user.click(reviewCheckbox);

    await waitFor(() => {
      expect(approveButton).toBeEnabled();
      publishButtons.forEach((btn) => expect(btn).toBeEnabled());
    });

    await user.click(publishButtons[0]);

    await waitFor(() => {
      expect(recipeService.transitionRecipeStatus).toHaveBeenCalledWith('rec-draft-1', {
        target_status: 'PUBLISHED',
      });
    });
  });
});

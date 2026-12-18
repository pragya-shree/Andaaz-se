import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AddRecipePage } from '@/pages/AddRecipePage';
import { CookbookPage } from '@/pages/CookbookPage';
import { RecordRecipePage } from '@/pages/RecordRecipePage';
import { RecipeEditorPage } from '@/pages/RecipeEditorPage';
import * as useApiHealthModule from '@/hooks/useApiHealth';
import * as useAudioRecorderModule from '@/hooks/useAudioRecorder';
import { ApiError } from '@/services/api';
import * as audioService from '@/services/audioService';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as recipeService from '@/services/recipeService';
import {
  ApiFamily,
  ApiFamilyMembership,
  ApiRecipe,
  AudioRecordingResponse,
  DevBootstrapResponse,
  RecipeExtractionJobResponse,
  TranscriptionJobResponse,
} from '@/types/api';

vi.mock('@/hooks/useApiHealth', () => ({
  useApiHealth: vi.fn(),
}));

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
  uploadAndConfirmRecipeAudio: vi.fn(),
  getAudioPlaybackUrl: vi.fn(),
  startAudioTranscription: vi.fn(),
  getAudioTranscription: vi.fn(),
  extractRecipeFromAudio: vi.fn(),
  getAudioExtraction: vi.fn(),
  extractRecipeDirectlyFromAudio: vi.fn(),
}));

const MOCK_USER = {
  user_id: 'user-member-1',
  name: 'Kamla Mehta (Dadi)',
  email: 'dadi@example.com',
  preferred_language: 'Hinglish',
  created_at: '2026-12-18T00:00:00Z',
  updated_at: '2026-12-18T00:00:00Z',
};

const MOCK_FAMILY: ApiFamily = {
  family_id: 'fam-1',
  family_name: 'Mehta Parivaar Kitchen',
  require_owner_approval: true,
  owner_id: 'user-owner-1',
  created_at: '2026-12-18T00:00:00Z',
};

const MEMBER_MEMBERSHIP: ApiFamilyMembership = {
  membership_id: 'mem-2',
  family_id: 'fam-1',
  user_id: 'user-member-1',
  role: 'MEMBER',
  relation: 'Grandmother',
  joined_at: '2026-12-18T00:00:00Z',
};

const MOCK_BOOT: DevBootstrapResponse = {
  user: MOCK_USER,
  families: [MOCK_FAMILY],
  auth_mode: 'development-header',
  dev_auth_header: 'X-Dev-User-Id',
};

function makeRecipe(overrides: Partial<ApiRecipe> = {}): ApiRecipe {
  return {
    recipe_id: 'rec-1',
    family_id: 'fam-1',
    contributor_id: 'user-member-1',
    contributor_name: 'Kamla Mehta (Dadi)',
    title: 'Untitled Spoken Recipe',
    description: null,
    category: null,
    preparation_time: null,
    servings: null,
    original_language: 'Hinglish',
    original_transcript: null,
    audio_reference: null,
    family_story: null,
    status: 'DRAFT',
    created_at: '2026-12-18T00:00:00Z',
    updated_at: '2026-12-18T00:00:00Z',
    ingredients: [],
    instructions: [],
    ...overrides,
  };
}

describe('Simplified Grandmother Record Recipe & Write a Recipe flows', () => {
  const originalCreateObjectUrl = URL.createObjectURL;
  const originalRevokeObjectUrl = URL.revokeObjectURL;

  beforeEach(() => {
    vi.mocked(recipeService.createRecipe).mockReset();
    vi.mocked(recipeService.updateRecipe).mockReset();
    vi.mocked(recipeService.getRecipe).mockReset();
    vi.mocked(recipeService.listRecipes).mockReset();
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockReset();
    vi.mocked(audioService.startAudioTranscription).mockReset();
    vi.mocked(audioService.extractRecipeFromAudio).mockReset();
    vi.mocked(audioService.extractRecipeDirectlyFromAudio).mockReset();
    vi.clearAllMocks();

    URL.createObjectURL = vi.fn(() => 'blob:local-recording');
    URL.revokeObjectURL = vi.fn();

    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(devAuth.withDevSession).mockImplementation(async (action) =>
      action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    );
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(MEMBER_MEMBERSHIP);
    vi.mocked(recipeService.listRecipes).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(audioService.getAudioTranscription).mockRejectedValue(
      new ApiError('Not found', 404)
    );
    vi.mocked(audioService.getAudioExtraction).mockRejectedValue(
      new ApiError('Not found', 404)
    );
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 's3-configured',
      },
      loading: false,
      error: null,
    });
  });

  afterEach(() => {
    URL.createObjectURL = originalCreateObjectUrl;
    URL.revokeObjectURL = originalRevokeObjectUrl;
    vi.restoreAllMocks();
  });

  it('records, falls back cleanly without AWS, leaves missing quantities unspecified, prevents duplicate saves, and appears in Cookbook', async () => {
    const user = userEvent.setup();
    const recorded = new File(['mic-bytes'], 'besan-ladoo.webm', { type: 'audio/webm' });

    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
      },
      loading: false,
      error: null,
    });
    vi.spyOn(useAudioRecorderModule, 'useAudioRecorder').mockReturnValue({
      isSupported: true,
      status: 'COMPLETED',
      permissionState: 'granted',
      durationSeconds: 18,
      recordedFile: recorded,
      previewUrl: 'blob:recorded-ladoo',
      error: null,
      startRecording: vi.fn(),
      pauseRecording: vi.fn(),
      resumeRecording: vi.fn(),
      stopRecording: vi.fn(),
      resetRecording: vi.fn(),
    });

    const savedDraft = makeRecipe({
      recipe_id: 'rec-local-1',
      title: 'Dadi Ke Besan Ladoo',
      ingredients: [
        {
          ingredient_id: 'ing-1',
          recipe_id: 'rec-local-1',
          name: 'Besan',
          quantity: 'Not specified',
          original_phrase: 'Besan',
          certainty: 'UNKNOWN',
          display_order: 0,
        },
      ],
      instructions: [
        {
          instruction_id: 'step-1',
          recipe_id: 'rec-local-1',
          step_number: 1,
          instruction: 'Roast besan on low flame until aromatic.',
        },
      ],
    });

    let resolveCreate!: (value: ApiRecipe) => void;
    vi.mocked(recipeService.createRecipe)
      .mockRejectedValueOnce(new ApiError('Server temporarily busy', 503))
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveCreate = resolve;
          })
      );
    vi.mocked(recipeService.listRecipes).mockResolvedValueOnce({
      items: [savedDraft],
      total: 1,
      limit: 50,
      offset: 0,
    });

    const { container } = render(
      <MemoryRouter initialEntries={['/record']}>
        <Routes>
          <Route path="/record" element={<RecordRecipePage />} />
          <Route path="/cookbook" element={<CookbookPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('heading', { name: "Let's save a family recipe" })
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /listen to recording/i })).toBeInTheDocument();
    expect(container.querySelector('audio')?.getAttribute('src')).toBe('blob:recorded-ladoo');

    // Screen 1 -> Screen 2 fallback when AWS is not configured
    await user.click(screen.getByRole('button', { name: /^continue$/i }));
    expect(
      await screen.findByText(/automatic recipe writing is not turned on right now/i)
    ).toBeInTheDocument();
    expect(container.querySelector('audio')?.getAttribute('src')).toBe('blob:recorded-ladoo');

    // Screen 2 -> Screen 3 manual review & add details (preserves recording)
    expect(
      screen.getByRole('link', { name: /skip recording & write recipe/i })
    ).toBeInTheDocument();
    expect(
      screen.getByText('Start a recipe without using a voice recording.')
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^add recipe details$/i }));
    expect(container.querySelector('audio')?.getAttribute('src')).toBe('blob:recorded-ladoo');

    // Empty fields and technical labels must not clutter the screen
    expect(screen.queryByText('EXPLICIT')).not.toBeInTheDocument();
    expect(screen.queryByText('INFERRED')).not.toBeInTheDocument();
    expect(screen.queryByText('UNKNOWN')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/preparation time/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/servings/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/recipe name/i), 'Dadi Ke Besan Ladoo');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Add ingredient WITHOUT specifying quantity — must not force or invent a measurement
    await user.click(screen.getByRole('button', { name: /add ingredient/i }));
    await user.type(screen.getByLabelText(/^ingredient$/i), 'Besan');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Verify fake quantity is not displayed in review list
    expect(screen.getByText('Besan')).toBeInTheDocument();
    expect(screen.queryByText(/andaaz se/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/not specified/i)).not.toBeInTheDocument();

    // Add cooking step
    await user.click(screen.getByRole('button', { name: /add step/i }));
    await user.type(
      screen.getByLabelText(/^step 1$/i),
      'Roast besan on low flame until aromatic.'
    );
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Add optional family story
    await user.click(screen.getByRole('button', { name: /add family story \(optional\)/i }));
    await user.type(
      screen.getByLabelText(/family story or tip \(optional\)/i),
      'Made every Diwali morning.'
    );
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    const saveBtn = screen.getByRole('button', { name: /^save recipe$/i });

    // First attempt fails: shows error, does not fake success, preserves audio
    await user.click(saveBtn);
    expect(await screen.findByText(/server temporarily busy/i)).toBeInTheDocument();
    expect(
      screen.queryByText(/your recipe has been saved to the family cookbook!/i)
    ).not.toBeInTheDocument();

    // Rapid double-click while in flight triggers only ONE createRecipe request
    await user.click(saveBtn);
    await user.click(saveBtn);
    expect(recipeService.createRecipe).toHaveBeenCalledTimes(2);
    expect(recipeService.createRecipe).toHaveBeenLastCalledWith(
      expect.objectContaining({
        family_id: 'fam-1',
        title: 'Dadi Ke Besan Ladoo',
        family_story: 'Made every Diwali morning.',
        ingredients: [
          expect.objectContaining({
            name: 'Besan',
            quantity: 'Not specified',
            certainty: 'UNKNOWN',
          }),
        ],
      })
    );

    resolveCreate(savedDraft);

    expect(
      await screen.findByText('Your recipe has been saved to the family cookbook!')
    ).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /view family cookbook/i }));
    expect(await screen.findByText('Dadi Ke Besan Ladoo')).toBeInTheDocument();
  });

  it('runs Speak -> Preparing -> AI Review with inline edits for name, ingredients, steps, and tips -> Save Recipe', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 's3-configured',
      },
      loading: false,
      error: null,
    });

    const confirmedAudio: AudioRecordingResponse = {
      audio_id: 'aud-s3-1',
      family_id: 'fam-1',
      uploader_id: 'user-member-1',
      recipe_id: null,
      original_filename: 'haldi-doodh.mp3',
      content_type: 'audio/mpeg',
      declared_size_bytes: 128,
      verified_size_bytes: 128,
      status: 'CONFIRMED',
      created_at: '2026-12-18T00:00:00Z',
      confirmed_at: '2026-12-18T00:01:00Z',
    };
    const completedTranscription: TranscriptionJobResponse = {
      job_id: 'job-1',
      audio_id: 'aud-s3-1',
      recipe_id: null,
      status: 'COMPLETED',
      language_code: 'hi-IN',
      detected_language: 'hi-IN',
      transcript_text: 'Ek glass doodh mein thoda sa haldi daalo.',
      error_message: null,
      created_at: '2026-12-18T00:01:00Z',
      started_at: '2026-12-18T00:01:00Z',
      completed_at: '2026-12-18T00:01:05Z',
      updated_at: '2026-12-18T00:01:05Z',
    };
    const extractedRecipe = makeRecipe({
      recipe_id: 'rec-s3-1',
      title: 'Haldi Doodh',
      original_language: 'Hindi',
      original_transcript: completedTranscription.transcript_text,
      audio_reference: 'audio://aud-s3-1',
      family_story: 'Warm bedtime drink in winter.',
      ingredients: [
        {
          ingredient_id: 'ing-ext-1',
          recipe_id: 'rec-s3-1',
          name: 'Turmeric',
          quantity: 'thoda sa',
          original_phrase: 'thoda sa haldi',
          certainty: 'INFERRED',
          display_order: 0,
        },
        {
          ingredient_id: 'ing-ext-2',
          recipe_id: 'rec-s3-1',
          name: 'Black Pepper',
          quantity: 'Not specified in transcript',
          original_phrase: 'kali mirch',
          certainty: 'UNKNOWN',
          display_order: 1,
        },
      ],
      instructions: [
        {
          instruction_id: 'step-ext-1',
          recipe_id: 'rec-s3-1',
          step_number: 1,
          instruction: 'Simmer milk with turmeric.',
        },
      ],
    });
    const completedExtraction: RecipeExtractionJobResponse = {
      extraction_id: 'ext-s3-1',
      audio_id: 'aud-s3-1',
      transcription_job_id: 'job-1',
      recipe_id: 'rec-s3-1',
      model_id: 'anthropic.claude-3-5-sonnet',
      status: 'COMPLETED',
      structured_recipe: {
        title: 'Haldi Doodh',
        description: null,
        family_story: 'Warm bedtime drink in winter.',
        category: 'Beverages',
        preparation_time: null,
        cooking_time: null,
        servings: 1,
        ingredients: [
          {
            name: 'Turmeric',
            quantity: 'thoda sa',
            original_phrase: 'thoda sa haldi',
            certainty: 'INFERRED',
          },
          {
            name: 'Black Pepper',
            quantity: null,
            original_phrase: 'kali mirch',
            certainty: 'UNKNOWN',
          },
        ],
        instructions: [{ step_number: 1, instruction: 'Simmer milk with turmeric.' }],
        cooking_tips: ['Serve hot before sleeping.'],
      },
      requires_human_review: true,
      error_message: null,
      created_at: '2026-12-18T00:01:10Z',
      started_at: '2026-12-18T00:01:10Z',
      completed_at: '2026-12-18T00:01:15Z',
      updated_at: '2026-12-18T00:01:15Z',
    };

    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockResolvedValueOnce(confirmedAudio);
    vi.mocked(audioService.startAudioTranscription).mockResolvedValueOnce(
      completedTranscription
    );
    vi.mocked(audioService.extractRecipeFromAudio).mockResolvedValueOnce(completedExtraction);
    vi.mocked(recipeService.getRecipe).mockResolvedValueOnce(extractedRecipe);
    vi.mocked(recipeService.updateRecipe).mockResolvedValueOnce({
      ...extractedRecipe,
      title: 'Dadi Ka Haldi Doodh',
    });

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    await user.click(screen.getByRole('button', { name: 'Hindi' }));

    const fileInput = screen.getByLabelText(/or choose a saved audio recording/i);
    await user.upload(
      fileInput,
      new File(['audio-bytes'], 'haldi-doodh.mp3', { type: 'audio/mpeg' })
    );

    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    // Screen 3 appears with extracted recipe, missing quantity hidden, tips shown, no technical labels
    expect(await screen.findByRole('button', { name: 'Haldi Doodh' })).toBeInTheDocument();
    expect(screen.getByText('Black Pepper')).toBeInTheDocument();
    expect(screen.queryByText(/not specified in transcript/i)).not.toBeInTheDocument();
    expect(screen.queryByText('INFERRED')).not.toBeInTheDocument();
    expect(screen.getByText(/Warm bedtime drink in winter\./)).toBeInTheDocument();

    // Tap recipe name to edit inline
    await user.click(screen.getByRole('button', { name: 'Haldi Doodh' }));
    const titleInput = screen.getByLabelText('Recipe name');
    await user.clear(titleInput);
    await user.type(titleInput, 'Dadi Ka Haldi Doodh');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Tap first ingredient to edit inline
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    const ingInput = screen.getByLabelText(/^ingredient$/i);
    await user.clear(ingInput);
    await user.type(ingInput, 'Organic Haldi');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Tap first step to edit inline
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[2]);
    const stepInput = screen.getByLabelText(/^step 1$/i);
    await user.clear(stepInput);
    await user.type(stepInput, 'Boil milk slowly with organic haldi.');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    // Save Recipe updates existing draft (never calls createRecipe)
    await user.click(screen.getByRole('button', { name: /^save recipe$/i }));

    await waitFor(() => {
      expect(recipeService.updateRecipe).toHaveBeenCalledWith(
        'rec-s3-1',
        expect.objectContaining({
          title: 'Dadi Ka Haldi Doodh',
          original_language: 'Hindi',
          ingredients: [
            expect.objectContaining({
              name: 'Organic Haldi',
              quantity: 'thoda sa',
              certainty: 'INFERRED',
            }),
            expect.objectContaining({
              name: 'Black Pepper',
              quantity: 'Not specified',
              certainty: 'UNKNOWN',
            }),
          ],
          instructions: [
            { step_number: 1, instruction: 'Boil milk slowly with organic haldi.' },
          ],
        })
      );
    });
    expect(recipeService.createRecipe).not.toHaveBeenCalled();
    expect(
      await screen.findByText('Your recipe has been saved to the family cookbook!')
    ).toBeInTheDocument();
  });

  it('supports simple manual Write a Recipe Instead flow without mandatory quantities or extra metadata', async () => {
    const user = userEvent.setup();
    const createdManual = makeRecipe({
      recipe_id: 'rec-manual-1',
      title: 'Aloo Paratha',
      family_story: 'Served with fresh homemade butter.',
      ingredients: [
        {
          ingredient_id: 'ing-m1',
          recipe_id: 'rec-manual-1',
          name: 'Whole Wheat Flour',
          quantity: '2 cups',
          original_phrase: '2 cups Whole Wheat Flour',
          certainty: 'UNKNOWN',
          display_order: 0,
        },
        {
          ingredient_id: 'ing-m2',
          recipe_id: 'rec-manual-1',
          name: 'Ajwain',
          quantity: 'Not specified',
          original_phrase: 'Ajwain',
          certainty: 'UNKNOWN',
          display_order: 1,
        },
      ],
      instructions: [
        {
          instruction_id: 'step-m1',
          recipe_id: 'rec-manual-1',
          step_number: 1,
          instruction: 'Knead soft dough and stuff with spiced potatoes.',
        },
      ],
    });

    vi.mocked(recipeService.createRecipe).mockResolvedValueOnce(createdManual);

    render(
      <MemoryRouter initialEntries={['/editor']}>
        <Routes>
          <Route path="/editor" element={<RecipeEditorPage />} />
          <Route path="/recipes/:recipeId/edit" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole('heading', { name: 'Write Your Recipe' })).toBeInTheDocument();
    expect(screen.queryByLabelText(/preparation time/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/category/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/certainty/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText('Recipe name'), 'Aloo Paratha');

    await user.type(screen.getByLabelText('Ingredient 1'), 'Whole Wheat Flour');
    await user.type(screen.getAllByLabelText('Amount (optional)')[0], '2 cups');

    // Add second ingredient without quantity
    await user.click(screen.getByRole('button', { name: /add ingredient/i }));
    await user.type(screen.getByLabelText('Ingredient 2'), 'Ajwain');

    await user.type(
      screen.getByLabelText('Step 1'),
      'Knead soft dough and stuff with spiced potatoes.'
    );
    await user.type(
      screen.getByLabelText(/family story or tip/i),
      'Served with fresh homemade butter.'
    );

    await user.click(screen.getByRole('button', { name: /^save recipe$/i }));

    await waitFor(() => {
      expect(recipeService.createRecipe).toHaveBeenCalledWith(
        expect.objectContaining({
          family_id: 'fam-1',
          title: 'Aloo Paratha',
          family_story: 'Served with fresh homemade butter.',
          ingredients: [
            expect.objectContaining({
              name: 'Whole Wheat Flour',
              quantity: '2 cups',
            }),
            expect.objectContaining({
              name: 'Ajwain',
              quantity: 'Not specified',
            }),
          ],
          instructions: [
            {
              step_number: 1,
              instruction: 'Knead soft dough and stuff with spiced potatoes.',
            },
          ],
        })
      );
    });

    expect(
      await screen.findByText('Your recipe has been saved to the family cookbook!')
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /edit saved recipe/i })).toHaveAttribute(
      'href',
      '/recipes/rec-manual-1/edit'
    );
  });

  it('navigates from fallback Skip Recording & Write Recipe to a fresh manual recipe without keeping the recording', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
      },
      loading: false,
      error: null,
    });

    const { container } = render(
      <MemoryRouter initialEntries={['/record']}>
        <Routes>
          <Route path="/record" element={<RecordRecipePage />} />
          <Route path="/editor" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    await user.upload(
      screen.getByLabelText(/or choose a saved audio recording/i),
      new File(['audio'], 'chai.webm', { type: 'audio/webm' })
    );
    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    expect(
      await screen.findByText('Start a recipe without using a voice recording.')
    ).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /skip recording & write recipe/i }));

    expect(await screen.findByRole('heading', { name: 'Write Your Recipe' })).toBeInTheDocument();
    expect(container.querySelector('audio')).toBeNull();
  });

  it('presents the two distinct methods on AddRecipePage and navigates cleanly to each flow', async () => {
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/add-recipe']}>
        <Routes>
          <Route path="/add-recipe" element={<AddRecipePage />} />
          <Route path="/record" element={<RecordRecipePage />} />
          <Route path="/editor" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      screen.getByRole('heading', { name: 'How would you like to add your recipe?' })
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'TELL YOUR RECIPE' })).toBeInTheDocument();
    expect(
      screen.getByText("Speak naturally. We'll help turn your words into a recipe.")
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'WRITE YOUR RECIPE' })).toBeInTheDocument();
    expect(
      screen.getByText(
        'Add ingredients and cooking steps yourself. You can also record a special tip.'
      )
    ).toBeInTheDocument();

    // Navigate to TELL YOUR RECIPE and back
    await user.click(screen.getByRole('link', { name: /tell your recipe/i }));
    expect(
      await screen.findByRole('heading', { name: "Let's save a family recipe" })
    ).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: /back to recipe options/i }));

    // Navigate to WRITE YOUR RECIPE
    await user.click(screen.getByRole('link', { name: /write your recipe/i }));
    expect(await screen.findByRole('heading', { name: 'Write Your Recipe' })).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Record a special tip or family story.' })
    ).toBeInTheDocument();
  });

  it('keeps Write Your Recipe manual recipe saved without AWS when an optional voice tip is recorded locally', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
      },
      loading: false,
      error: null,
    });
    vi.spyOn(useAudioRecorderModule, 'useAudioRecorder').mockReturnValue({
      isSupported: true,
      status: 'COMPLETED',
      permissionState: 'granted',
      durationSeconds: 18,
      recordedFile: new File(['tip-audio'], 'dadi-tip.webm', { type: 'audio/webm' }),
      previewUrl: 'blob:dadi-tip-preview',
      error: null,
      startRecording: vi.fn(),
      pauseRecording: vi.fn(),
      resumeRecording: vi.fn(),
      stopRecording: vi.fn(),
      resetRecording: vi.fn(),
    });

    const createdManual = makeRecipe({
      recipe_id: 'rec-manual-tip-local',
      title: 'Kheer with Cardamom',
      status: 'DRAFT',
      ingredients: [
        {
          ingredient_id: 'ing-k1',
          recipe_id: 'rec-manual-tip-local',
          name: 'Basmati Rice',
          quantity: 'Not specified',
          original_phrase: 'Basmati Rice',
          certainty: 'UNKNOWN',
          display_order: 0,
        },
      ],
      instructions: [
        {
          instruction_id: 'step-k1',
          recipe_id: 'rec-manual-tip-local',
          step_number: 1,
          instruction: 'Simmer slowly in full-cream milk.',
        },
      ],
    });
    vi.mocked(recipeService.createRecipe).mockResolvedValueOnce(createdManual);

    const { container } = render(
      <MemoryRouter initialEntries={['/editor']}>
        <Routes>
          <Route path="/editor" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole('heading', { name: 'Write Your Recipe' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /listen to recording/i })).toBeInTheDocument();
    expect(container.querySelector('audio')).toHaveAttribute('src', 'blob:dadi-tip-preview');

    await user.type(screen.getByLabelText('Recipe name'), 'Kheer with Cardamom');
    await user.type(screen.getByLabelText('Ingredient 1'), 'Basmati Rice');
    await user.type(screen.getByLabelText('Step 1'), 'Simmer slowly in full-cream milk.');
    await user.click(screen.getByRole('button', { name: /^save recipe$/i }));

    await waitFor(() => {
      expect(recipeService.createRecipe).toHaveBeenCalledTimes(1);
    });
    expect(audioService.uploadAndConfirmRecipeAudio).not.toHaveBeenCalled();
    expect(audioService.extractRecipeFromAudio).not.toHaveBeenCalled();

    expect(
      await screen.findByText('Your recipe has been saved to the family cookbook!')
    ).toBeInTheDocument();
    expect(
      screen.getByText(/online voice storage is not turned on right now/i)
    ).toBeInTheDocument();
    expect(container.querySelector('audio')).toHaveAttribute('src', 'blob:dadi-tip-preview');
  });

  it('saves Write Your Recipe with supplementary cloud voice note without overwriting manual ingredients or steps and shows in Cookbook', async () => {
    const user = userEvent.setup();
    vi.spyOn(useAudioRecorderModule, 'useAudioRecorder').mockReturnValue({
      isSupported: true,
      status: 'COMPLETED',
      permissionState: 'granted',
      durationSeconds: 15,
      recordedFile: new File(['tip-audio'], 'poha-tip.webm', { type: 'audio/webm' }),
      previewUrl: 'blob:poha-tip-preview',
      error: null,
      startRecording: vi.fn(),
      pauseRecording: vi.fn(),
      resumeRecording: vi.fn(),
      stopRecording: vi.fn(),
      resetRecording: vi.fn(),
    });

    const createdManual = makeRecipe({
      recipe_id: 'rec-manual-tip-cloud',
      title: 'Kanda Poha',
      status: 'DRAFT',
      ingredients: [
        {
          ingredient_id: 'ing-p1',
          recipe_id: 'rec-manual-tip-cloud',
          name: 'Flattened Rice',
          quantity: '2 cups',
          original_phrase: '2 cups Flattened Rice',
          certainty: 'UNKNOWN',
          display_order: 0,
        },
      ],
      instructions: [
        {
          instruction_id: 'step-p1',
          recipe_id: 'rec-manual-tip-cloud',
          step_number: 1,
          instruction: 'Rinse poha gently and toss with mustard tempering.',
        },
      ],
    });
    const refreshedManualWithAudio = makeRecipe({
      ...createdManual,
      audio_reference: 'audio://aud-tip-1',
      original_transcript: 'Always squeeze fresh lemon only after turning off the stove.',
    });

    vi.mocked(recipeService.createRecipe).mockResolvedValueOnce(createdManual);
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockResolvedValueOnce({
      audio_id: 'aud-tip-1',
      family_id: 'fam-1',
      recipe_id: 'rec-manual-tip-cloud',
      uploader_id: 'user-1',
      original_filename: 'poha-tip.webm',
      content_type: 'audio/webm',
      declared_size_bytes: 9,
      verified_size_bytes: 9,
      status: 'CONFIRMED',
      created_at: '2026-12-18T12:00:00Z',
      confirmed_at: '2026-12-18T12:00:01Z',
    });
    vi.mocked(audioService.startAudioTranscription).mockResolvedValueOnce({
      job_id: 'tx-tip-1',
      audio_id: 'aud-tip-1',
      recipe_id: 'rec-manual-tip-cloud',
      language_code: 'hi-IN',
      detected_language: 'hi-IN',
      status: 'COMPLETED',
      transcript_text: 'Always squeeze fresh lemon only after turning off the stove.',
      error_message: null,
      created_at: '2026-12-18T12:00:00Z',
      started_at: '2026-12-18T12:00:01Z',
      completed_at: '2026-12-18T12:00:02Z',
      updated_at: '2026-12-18T12:00:02Z',
    });
    vi.mocked(recipeService.getRecipe).mockResolvedValueOnce(refreshedManualWithAudio);
    vi.mocked(recipeService.listRecipes).mockResolvedValueOnce({
      items: [refreshedManualWithAudio],
      total: 1,
      limit: 50,
      offset: 0,
    });

    render(
      <MemoryRouter initialEntries={['/editor']}>
        <Routes>
          <Route path="/editor" element={<RecipeEditorPage />} />
          <Route path="/cookbook" element={<CookbookPage />} />
        </Routes>
      </MemoryRouter>
    );

    await user.type(await screen.findByLabelText('Recipe name'), 'Kanda Poha');
    await user.type(screen.getByLabelText('Ingredient 1'), 'Flattened Rice');
    await user.type(screen.getAllByLabelText('Amount (optional)')[0], '2 cups');
    await user.type(
      screen.getByLabelText('Step 1'),
      'Rinse poha gently and toss with mustard tempering.'
    );
    await user.click(screen.getByRole('button', { name: /^save recipe$/i }));

    await waitFor(() => {
      expect(audioService.uploadAndConfirmRecipeAudio).toHaveBeenCalledWith(
        expect.objectContaining({
          familyId: 'fam-1',
          recipeId: 'rec-manual-tip-cloud',
        })
      );
    });
    expect(audioService.extractRecipeFromAudio).not.toHaveBeenCalled();
    expect(
      await screen.findByText(
        'Your recipe, voice recording, and spoken words are saved in the family cookbook.'
      )
    ).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /view family cookbook/i }));
    expect(await screen.findByText('Kanda Poha')).toBeInTheDocument();
  });

  it('shows Google AI consent before uploading to Gemini, supports cancelling, and extracts + saves recipe on approval', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
        ai_extraction_enabled: true,
        ai_provider: 'gemini',
      },
      loading: false,
      error: null,
    });

    vi.mocked(audioService.extractRecipeDirectlyFromAudio).mockResolvedValueOnce({
      model_id: 'gemini-3.8-flash',
      language_hint: 'Hinglish',
      original_transcript: 'Pehle thoda sa ghee garam karein, phir suji bhunein.',
      requires_human_review: true,
      structured_recipe: {
        title: 'Suji Halwa',
        description: null,
        family_story: null,
        category: null,
        preparation_time: null,
        cooking_time: null,
        servings: null,
        ingredients: [
          {
            name: 'Suji',
            quantity: '1 cup',
            original_phrase: '1 cup suji',
            certainty: 'EXPLICIT',
          },
          {
            name: 'Ghee',
            quantity: null,
            original_phrase: 'thoda sa ghee',
            certainty: 'UNKNOWN',
          },
        ],
        instructions: [
          {
            step_number: 1,
            instruction: 'Warm ghee and roast suji slowly.',
          },
        ],
        cooking_tips: ['Keep stirring so suji roasts evenly.'],
      },
    });

    const savedHalwa = makeRecipe({
      recipe_id: 'rec-gemini-1',
      title: 'Dadi Suji Halwa',
      original_language: 'Hinglish',
      original_transcript: 'Pehle thoda sa ghee garam karein, phir suji bhunein.',
      family_story: 'Keep stirring so suji roasts evenly.',
      status: 'DRAFT',
    });
    vi.mocked(recipeService.createRecipe).mockResolvedValueOnce(savedHalwa);

    render(
      <MemoryRouter initialEntries={['/record']}>
        <Routes>
          <Route path="/record" element={<RecordRecipePage />} />
        </Routes>
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    await user.upload(
      screen.getByLabelText(/or choose a saved audio recording/i),
      new File(['halwa-voice'], 'halwa.webm', { type: 'audio/webm' })
    );

    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    // Consent notice appears before sending audio to Google AI
    expect(
      await screen.findByRole('heading', { name: 'Ready to prepare your recipe?' })
    ).toBeInTheDocument();
    expect(screen.getByText(/sent to Google's AI service/i)).toBeInTheDocument();
    expect(audioService.extractRecipeDirectlyFromAudio).not.toHaveBeenCalled();

    // User can cancel cleanly without losing the recording
    await user.click(screen.getByRole('button', { name: /^cancel$/i }));
    expect(
      await screen.findByRole('heading', { name: "Let's save a family recipe" })
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /listen to recording/i })).toBeInTheDocument();
    expect(audioService.extractRecipeDirectlyFromAudio).not.toHaveBeenCalled();

    // Proceed again and confirm consent
    await user.click(screen.getByRole('button', { name: /^continue$/i }));
    await user.click(screen.getByRole('button', { name: /yes, prepare my recipe/i }));

    await waitFor(() => {
      expect(audioService.extractRecipeDirectlyFromAudio).toHaveBeenCalledWith(
        expect.objectContaining({
          familyId: 'fam-1',
          language: 'Hinglish',
        })
      );
    });

    expect(await screen.findByRole('button', { name: /suji halwa/i })).toBeInTheDocument();
    expect(screen.queryByText(/not specified/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/EXPLICIT|UNKNOWN/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /suji halwa/i }));
    const titleInput = screen.getByLabelText('Recipe name');
    await user.clear(titleInput);
    await user.type(titleInput, 'Dadi Suji Halwa');
    await user.click(screen.getByRole('button', { name: /^done$/i }));

    await user.click(screen.getByRole('button', { name: /^save recipe$/i }));

    await waitFor(() => {
      expect(recipeService.createRecipe).toHaveBeenCalledWith(
        expect.objectContaining({
          family_id: 'fam-1',
          title: 'Dadi Suji Halwa',
          original_transcript: 'Pehle thoda sa ghee garam karein, phir suji bhunein.',
        })
      );
    });
    expect(
      await screen.findByText('Your recipe has been saved to the family cookbook!')
    ).toBeInTheDocument();
  });

  it('falls back cleanly on Gemini 429 quota error while preserving the recording for manual entry', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
        ai_extraction_enabled: true,
        ai_provider: 'gemini',
      },
      loading: false,
      error: null,
    });
    vi.mocked(audioService.extractRecipeDirectlyFromAudio).mockRejectedValueOnce(
      new ApiError('Google Gemini quota reached.', 429)
    );

    render(
      <MemoryRouter initialEntries={['/record']}>
        <Routes>
          <Route path="/record" element={<RecordRecipePage />} />
        </Routes>
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    await user.upload(
      screen.getByLabelText(/or choose a saved audio recording/i),
      new File(['poha-voice'], 'poha.webm', { type: 'audio/webm' })
    );
    await user.click(screen.getByRole('button', { name: /^continue$/i }));
    await user.click(screen.getByRole('button', { name: /yes, prepare my recipe/i }));

    expect(await screen.findByText(/daily limit was reached/i)).toBeInTheDocument();
    expect(screen.getByLabelText('Recorded recipe audio')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^add recipe details$/i })).toBeInTheDocument();
  });

  it('shows clear timeout message on 504, preserves recording, and allows retrying without re-recording', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
        ai_extraction_enabled: true,
        ai_provider: 'gemini',
      },
      loading: false,
      error: null,
    });
    vi.mocked(audioService.extractRecipeDirectlyFromAudio)
      .mockRejectedValueOnce(new ApiError('Preparing your recipe took too long just now.', 504))
      .mockResolvedValueOnce({
        model_id: 'gemini-3.8-flash',
        language_hint: 'Hinglish',
        original_transcript: 'Boil water and add tea leaves.',
        requires_human_review: true,
        structured_recipe: {
          title: 'Evening Chai',
          description: null,
          family_story: null,
          category: null,
          preparation_time: null,
          cooking_time: null,
          servings: null,
          ingredients: [],
          instructions: [{ step_number: 1, instruction: 'Boil water and add tea leaves.' }],
          cooking_tips: [],
        },
      });

    render(
      <MemoryRouter initialEntries={['/record']}>
        <Routes>
          <Route path="/record" element={<RecordRecipePage />} />
        </Routes>
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    await user.upload(
      screen.getByLabelText(/or choose a saved audio recording/i),
      new File(['chai-voice'], 'chai.webm', { type: 'audio/webm' })
    );
    await user.click(screen.getByRole('button', { name: /^continue$/i }));
    await user.click(screen.getByRole('button', { name: /yes, prepare my recipe/i }));

    expect(
      await screen.findByText(/preparing your recipe took too long just now/i)
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Recorded recipe audio')).toBeInTheDocument();

    // Retry directly without re-recording
    await user.click(screen.getByRole('button', { name: /try preparing again/i }));
    expect(await screen.findByRole('button', { name: /evening chai/i })).toBeInTheDocument();
  });
});

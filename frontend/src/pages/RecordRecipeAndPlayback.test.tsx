import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RecordRecipePage } from '@/pages/RecordRecipePage';
import { RecipeDetailsPage } from '@/pages/RecipeDetailsPage';
import * as useApiHealthModule from '@/hooks/useApiHealth';
import * as useAudioRecorderModule from '@/hooks/useAudioRecorder';
import { ApiError } from '@/services/api';
import * as audioService from '@/services/audioService';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as recipeService from '@/services/recipeService';
import {
  ApiFamily,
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
}));

vi.mock('@/services/recipeService', () => ({
  createRecipe: vi.fn(),
  listRecipes: vi.fn(),
  getRecipe: vi.fn(),
  updateRecipe: vi.fn(),
}));

vi.mock('@/services/audioService', () => ({
  uploadAndConfirmRecipeAudio: vi.fn(),
  getAudioPlaybackUrl: vi.fn(),
  startAudioTranscription: vi.fn(),
  getAudioTranscription: vi.fn(() => Promise.reject(new ApiError('Not found', 404))),
  extractRecipeFromAudio: vi.fn(),
  getAudioExtraction: vi.fn(() => Promise.reject(new ApiError('Not found', 404))),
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

function makeRecipe(overrides: Partial<ApiRecipe> = {}): ApiRecipe {
  return {
    recipe_id: 'rec-new-1',
    family_id: 'fam-1',
    contributor_id: 'user-owner-1',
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
    created_at: '2026-12-17T00:00:00Z',
    updated_at: '2026-12-17T00:00:00Z',
    ingredients: [],
    instructions: [],
    ...overrides,
  };
}

describe('RecordRecipePage and RecipeDetailsPage audio flows', () => {
  const originalCreateObjectUrl = URL.createObjectURL;
  const originalRevokeObjectUrl = URL.revokeObjectURL;

  beforeEach(() => {
    devAuth.clearDevSession();
    vi.clearAllMocks();
    URL.createObjectURL = vi.fn(() => 'blob:local-audio-preview');
    URL.revokeObjectURL = vi.fn();

    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(devAuth.withDevSession).mockImplementation(async (action) =>
      action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    );
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(recipeService.listRecipes).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'ok',
        service: 'andaaz-se-api',
        environment: 'development',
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

  it('shows minimal grandmother-first Screen 1 without AWS jargon and offers honest fallback when cloud AI is unavailable', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'ok',
        service: 'andaaz-se-api',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
      },
      loading: false,
      error: null,
    });

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('heading', { name: "Let's save a family recipe" })
    ).toBeInTheDocument();
    expect(
      screen.getByText('Tell us how you make it. Take your time.')
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hindi' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hinglish' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'English' })).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /back to recipe options/i })
    ).toHaveAttribute('href', '/add-recipe');
    expect(screen.queryByText(/aws s3/i)).not.toBeInTheDocument();

    const fileInput = screen.getByLabelText(/or choose a saved audio recording/i);
    await user.upload(
      fileInput,
      new File(['voice-bytes'], 'dadi-memo.mp3', { type: 'audio/mpeg' })
    );

    expect(screen.getByRole('button', { name: /listen to recording/i })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    expect(
      await screen.findByText(/automatic recipe writing is not turned on right now/i)
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^add recipe details$/i })).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /skip recording & write recipe/i })
    ).toHaveAttribute('href', '/editor');
    expect(
      screen.getByText('Start a recipe without using a voice recording.')
    ).toBeInTheDocument();
    expect(recipeService.createRecipe).not.toHaveBeenCalled();
  });

  it('shows Preparing your recipe..., handles 503 failure honestly, and preserves recording for manual fallback', async () => {
    const user = userEvent.setup();
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockRejectedValueOnce(
      new ApiError('AWS S3 audio storage is not configured.', 503)
    );

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: "Let's save a family recipe" });
    const fileInput = screen.getByLabelText(/or choose a saved audio recording/i);
    await user.upload(
      fileInput,
      new File(['voice-bytes'], 'dadi-memo.mp3', { type: 'audio/mpeg' })
    );

    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    expect(
      await screen.findByText(/automatic recipe writing is not available right now/i)
    ).toBeInTheDocument();
    expect(screen.getByLabelText('audio', { exact: false })).toBeInTheDocument();
  });

  it('automatically uploads, transcribes, extracts, and transitions to Review Your Recipe', async () => {
    const user = userEvent.setup();
    const recorded = new File(['mic-bytes'], 'kheer.webm', { type: 'audio/webm' });

    vi.spyOn(useAudioRecorderModule, 'useAudioRecorder').mockReturnValue({
      isSupported: true,
      status: 'COMPLETED',
      permissionState: 'granted',
      durationSeconds: 12,
      recordedFile: recorded,
      previewUrl: 'blob:recorded-mic',
      error: null,
      startRecording: vi.fn(),
      pauseRecording: vi.fn(),
      resumeRecording: vi.fn(),
      stopRecording: vi.fn(),
      resetRecording: vi.fn(),
    });

    let resolveUpload!: (value: AudioRecordingResponse) => void;
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveUpload = resolve;
        })
    );
    const completedTranscription: TranscriptionJobResponse = {
      job_id: 'job-1',
      audio_id: 'aud-mic-1',
      recipe_id: null,
      status: 'COMPLETED',
      language_code: 'hi-IN',
      detected_language: 'hi-IN',
      transcript_text: 'Doodh mein thoda sa kesar daal kar pakaayein.',
      error_message: null,
      created_at: '2026-12-18T00:00:00Z',
      started_at: '2026-12-18T00:00:00Z',
      completed_at: '2026-12-18T00:00:05Z',
      updated_at: '2026-12-18T00:00:05Z',
    };
    const completedExtraction: RecipeExtractionJobResponse = {
      extraction_id: 'ext-1',
      audio_id: 'aud-mic-1',
      transcription_job_id: 'job-1',
      recipe_id: 'rec-mic-1',
      model_id: 'anthropic.claude-3-5-sonnet',
      status: 'COMPLETED',
      structured_recipe: {
        title: 'Kesar Kheer',
        description: null,
        family_story: 'Made on every festival morning.',
        category: null,
        preparation_time: null,
        cooking_time: null,
        servings: null,
        ingredients: [
          {
            name: 'Saffron',
            quantity: 'thoda sa',
            original_phrase: 'thoda sa kesar',
            certainty: 'INFERRED',
          },
        ],
        instructions: [{ step_number: 1, instruction: 'Simmer milk with saffron.' }],
        cooking_tips: [],
      },
      requires_human_review: true,
      error_message: null,
      created_at: '2026-12-18T00:00:10Z',
      started_at: '2026-12-18T00:00:10Z',
      completed_at: '2026-12-18T00:00:15Z',
      updated_at: '2026-12-18T00:00:15Z',
    };

    vi.mocked(audioService.startAudioTranscription).mockResolvedValueOnce(
      completedTranscription
    );
    vi.mocked(audioService.extractRecipeFromAudio).mockResolvedValueOnce(completedExtraction);
    vi.mocked(recipeService.getRecipe).mockResolvedValueOnce(
      makeRecipe({
        recipe_id: 'rec-mic-1',
        title: 'Kesar Kheer',
        family_story: 'Made on every festival morning.',
        original_transcript: completedTranscription.transcript_text,
        ingredients: [
          {
            ingredient_id: 'ing-1',
            recipe_id: 'rec-mic-1',
            name: 'Saffron',
            quantity: 'thoda sa',
            original_phrase: 'thoda sa kesar',
            certainty: 'INFERRED',
            display_order: 0,
          },
        ],
        instructions: [
          {
            instruction_id: 'step-1',
            recipe_id: 'rec-mic-1',
            step_number: 1,
            instruction: 'Simmer milk with saffron.',
          },
        ],
      })
    );

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/recording ready \(00:12\)/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^continue$/i }));

    expect(
      await screen.findByRole('heading', { name: 'Preparing your recipe...' })
    ).toBeInTheDocument();

    resolveUpload({
      audio_id: 'aud-mic-1',
      family_id: 'fam-1',
      uploader_id: 'user-owner-1',
      recipe_id: null,
      original_filename: 'kheer.webm',
      content_type: 'audio/webm',
      declared_size_bytes: 9,
      verified_size_bytes: 9,
      status: 'CONFIRMED',
      created_at: '2026-12-17T00:00:00Z',
      confirmed_at: '2026-12-17T00:01:00Z',
    });

    expect(await screen.findByRole('button', { name: 'Kesar Kheer' })).toBeInTheDocument();
    expect(screen.getByText('Saffron')).toBeInTheDocument();
    expect(screen.getByText(/Simmer milk with saffron\./)).toBeInTheDocument();
    expect(screen.getByText(/Made on every festival morning\./)).toBeInTheDocument();
    // Technical certainty labels must not clutter the grandmother review screen
    expect(screen.queryByText('INFERRED')).not.toBeInTheDocument();
  });

  it('shows recording indicator and large Stop Recording button while recording', async () => {
    vi.spyOn(useAudioRecorderModule, 'useAudioRecorder').mockReturnValue({
      isSupported: true,
      status: 'RECORDING',
      permissionState: 'granted',
      durationSeconds: 7,
      recordedFile: null,
      previewUrl: null,
      error: null,
      startRecording: vi.fn(),
      pauseRecording: vi.fn(),
      resumeRecording: vi.fn(),
      stopRecording: vi.fn(),
      resetRecording: vi.fn(),
    });

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    expect(await screen.findByText('Recording...')).toBeInTheDocument();
    expect(screen.getByText('00:07')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /stop recording/i })).toBeInTheDocument();
  });

  it('requests authorized playback URL on RecipeDetailsPage and handles expired playback links', async () => {
    const user = userEvent.setup();
    vi.mocked(recipeService.getRecipe).mockResolvedValue(
      makeRecipe({
        recipe_id: 'rec-audio-1',
        title: "Dadi's Kali Dal",
        audio_reference: 'audio://aud-42',
      })
    );
    vi.mocked(audioService.getAudioPlaybackUrl)
      .mockResolvedValueOnce({
        audio_id: 'aud-42',
        playback_url: 'https://s3.example.com/presigned-get-1',
        expires_in_seconds: 300,
        content_type: 'audio/webm',
      })
      .mockResolvedValueOnce({
        audio_id: 'aud-42',
        playback_url: 'https://s3.example.com/presigned-get-2',
        expires_in_seconds: 300,
        content_type: 'audio/webm',
      });

    const { container } = render(
      <MemoryRouter initialEntries={['/recipes/rec-audio-1']}>
        <Routes>
          <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      const audioEl = container.querySelector('audio');
      expect(audioEl).not.toBeNull();
      expect(audioEl?.getAttribute('src')).toBe('https://s3.example.com/presigned-get-1');
    });

    expect(audioService.getAudioPlaybackUrl).toHaveBeenCalledWith('aud-42');
    expect(screen.queryByText(/audio:\/\/aud-42/i)).not.toBeInTheDocument();

    const audioEl = container.querySelector('audio');
    expect(audioEl).not.toBeNull();
    fireEvent.error(audioEl!);

    expect(
      await screen.findByText(/temporary playback link expired or could not be played/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /refresh playback link/i }));

    await waitFor(() => {
      const refreshedAudio = container.querySelector('audio');
      expect(refreshedAudio?.getAttribute('src')).toBe('https://s3.example.com/presigned-get-2');
    });
  });

  it('shows playback error state when getAudioPlaybackUrl fails and unavailable state without audio', async () => {
    vi.mocked(recipeService.getRecipe).mockResolvedValueOnce(
      makeRecipe({
        recipe_id: 'rec-err-1',
        audio_reference: 'audio://aud-unconfirmed',
      })
    );
    vi.mocked(audioService.getAudioPlaybackUrl).mockRejectedValueOnce(
      new ApiError('Audio upload has not been confirmed yet.', 409)
    );

    render(
      <MemoryRouter initialEntries={['/recipes/rec-err-1']}>
        <Routes>
          <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/has not been confirmed yet and cannot be played/i)
    ).toBeInTheDocument();
  });
});

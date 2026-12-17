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
import { ApiFamily, ApiRecipe, AudioRecordingResponse, DevBootstrapResponse } from '@/types/api';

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

  it('shows honest local preview notice when S3 is not configured and handles 503 upload failure', async () => {
    const user = userEvent.setup();
    vi.mocked(useApiHealthModule.useApiHealth).mockReturnValue({
      health: {
        status: 'ok',
        service: 'andaaz-se-api',
        environment: 'development',
        aws_mode: 'local-foundation',
      },
      loading: false,
      error: null,
    });
    vi.mocked(recipeService.createRecipe).mockResolvedValue(makeRecipe());
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockRejectedValue(
      new ApiError('AWS S3 audio storage is not configured.', 503)
    );

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/local browser preview mode \(aws s3 is not configured\)/i)
    ).toBeInTheDocument();

    const fileInput = screen.getByLabelText(/or upload an existing audio recording/i);
    const audioFile = new File(['voice-bytes'], 'dadi-memo.mp3', { type: 'audio/mpeg' });
    await user.upload(fileInput, audioFile);

    expect(await screen.findByText(/local audio preview \(not yet saved to cloud\)/i)).toBeInTheDocument();

    const uploadButton = screen.getByRole('button', {
      name: /upload recording \(requires aws s3\)/i,
    });
    await waitFor(() => expect(uploadButton).toBeEnabled());
    await user.click(uploadButton);

    expect(await screen.findByText(/upload did not complete/i)).toBeInTheDocument();
    expect(
      screen.getByText(/aws s3 audio storage is not configured on the backend yet/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/recording saved and confirmed/i)).not.toBeInTheDocument();
  });

  it('creates draft, uploads recording with progress, confirms upload, and prevents duplicate submission', async () => {
    const user = userEvent.setup();
    vi.mocked(recipeService.createRecipe).mockResolvedValue(
      makeRecipe({ recipe_id: 'rec-saved-1', title: 'Nani Ka Achar' })
    );

    let resolveUpload!: (value: AudioRecordingResponse) => void;
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockImplementation(
      ({ onProgress }) => {
        onProgress?.({ loaded: 50, total: 100, percent: 50 });
        return new Promise((resolve) => {
          resolveUpload = resolve;
        });
      }
    );

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    const titleInput = screen.getByLabelText(/recipe title/i);
    await user.type(titleInput, 'Nani Ka Achar');

    const fileInput = screen.getByLabelText(/or upload an existing audio recording/i);
    const audioFile = new File(['voice-bytes'], 'achar.mp3', { type: 'audio/mpeg' });
    await user.upload(fileInput, audioFile);

    const saveButton = screen.getByRole('button', {
      name: /save recording to family cookbook/i,
    });
    await waitFor(() => expect(saveButton).toBeEnabled());

    await user.click(saveButton);
    // Attempt a duplicate click while the upload is still pending.
    await user.click(saveButton);

    expect(recipeService.createRecipe).toHaveBeenCalledTimes(1);
    expect(recipeService.createRecipe).toHaveBeenCalledWith({
      family_id: 'fam-1',
      title: 'Nani Ka Achar',
      original_language: 'Hinglish',
      ingredients: [],
      instructions: [],
    });
    expect(audioService.uploadAndConfirmRecipeAudio).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');

    resolveUpload({
      audio_id: 'aud-99',
      family_id: 'fam-1',
      uploader_id: 'user-owner-1',
      recipe_id: 'rec-saved-1',
      original_filename: 'achar.mp3',
      content_type: 'audio/mpeg',
      declared_size_bytes: 11,
      verified_size_bytes: 11,
      status: 'CONFIRMED',
      created_at: '2026-12-17T00:00:00Z',
      confirmed_at: '2026-12-17T00:01:00Z',
    });

    expect(
      await screen.findByText(/recording saved and confirmed \(achar\.mp3\)/i)
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /view recipe & playback/i })).toHaveAttribute(
      'href',
      '/recipes/rec-saved-1'
    );
  });

  it('reuses already created draft when upload fails and user retries', async () => {
    const user = userEvent.setup();
    vi.mocked(recipeService.createRecipe).mockResolvedValue(makeRecipe({ recipe_id: 'rec-retry-1' }));
    vi.mocked(audioService.uploadAndConfirmRecipeAudio)
      .mockRejectedValueOnce(new Error('S3 upload failed with HTTP 403.'))
      .mockResolvedValueOnce({
        audio_id: 'aud-retry-1',
        family_id: 'fam-1',
        uploader_id: 'user-owner-1',
        recipe_id: 'rec-retry-1',
        original_filename: 'retry.wav',
        content_type: 'audio/wav',
        declared_size_bytes: 5,
        verified_size_bytes: 5,
        status: 'CONFIRMED',
        created_at: '2026-12-17T00:00:00Z',
        confirmed_at: '2026-12-17T00:01:00Z',
      });

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    const fileInput = screen.getByLabelText(/or upload an existing audio recording/i);
    await user.upload(fileInput, new File(['audio'], 'retry.wav', { type: 'audio/wav' }));

    const saveButton = screen.getByRole('button', {
      name: /save recording to family cookbook/i,
    });
    await waitFor(() => expect(saveButton).toBeEnabled());
    await user.click(saveButton);

    expect(await screen.findByText(/s3 upload failed with http 403/i)).toBeInTheDocument();

    await user.click(saveButton);

    expect(await screen.findByText(/recording saved and confirmed \(retry\.wav\)/i)).toBeInTheDocument();
    expect(recipeService.createRecipe).toHaveBeenCalledTimes(1);
    expect(audioService.uploadAndConfirmRecipeAudio).toHaveBeenCalledTimes(2);
  });

  it('uploads a completed live recording from useAudioRecorder', async () => {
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
    vi.mocked(recipeService.createRecipe).mockResolvedValue(makeRecipe({ recipe_id: 'rec-mic-1' }));
    vi.mocked(audioService.uploadAndConfirmRecipeAudio).mockResolvedValue({
      audio_id: 'aud-mic-1',
      family_id: 'fam-1',
      uploader_id: 'user-owner-1',
      recipe_id: 'rec-mic-1',
      original_filename: 'kheer.webm',
      content_type: 'audio/webm',
      declared_size_bytes: 9,
      verified_size_bytes: 9,
      status: 'CONFIRMED',
      created_at: '2026-12-17T00:00:00Z',
      confirmed_at: '2026-12-17T00:01:00Z',
    });

    render(
      <MemoryRouter>
        <RecordRecipePage />
      </MemoryRouter>
    );

    expect(screen.getByText('00:12')).toBeInTheDocument();
    expect(screen.getByText(/kheer\.webm/i)).toBeInTheDocument();

    const saveButton = screen.getByRole('button', {
      name: /save recording to family cookbook/i,
    });
    await waitFor(() => expect(saveButton).toBeEnabled());
    await user.click(saveButton);

    expect(await screen.findByText(/recording saved and confirmed \(kheer\.webm\)/i)).toBeInTheDocument();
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

    // Simulate expired playback URL error from <audio> element.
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

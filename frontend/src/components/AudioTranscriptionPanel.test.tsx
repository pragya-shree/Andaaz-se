import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AudioTranscriptionPanel } from '@/components/AudioTranscriptionPanel';
import { ApiError } from '@/services/api';
import * as audioService from '@/services/audioService';
import { TranscriptionJobResponse } from '@/types/api';

vi.mock('@/services/audioService', () => ({
  startAudioTranscription: vi.fn(),
  getAudioTranscription: vi.fn(),
  extractRecipeFromAudio: vi.fn(),
  getAudioExtraction: vi.fn(() => Promise.reject(new ApiError('Not found', 404))),
}));

function makeJob(overrides: Partial<TranscriptionJobResponse> = {}): TranscriptionJobResponse {
  return {
    job_id: 'job-1',
    audio_id: 'aud-1',
    recipe_id: 'rec-1',
    status: 'IN_PROGRESS',
    language_code: 'hi-IN',
    detected_language: null,
    transcript_text: null,
    error_message: null,
    created_at: '2026-12-17T00:00:00Z',
    started_at: '2026-12-17T00:00:00Z',
    completed_at: null,
    updated_at: '2026-12-17T00:00:00Z',
    ...overrides,
  };
}

describe('AudioTranscriptionPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('requires explicit locale selection for Hinglish before starting and polls to completion', async () => {
    const user = userEvent.setup();
    const onCompleted = vi.fn();

    vi.mocked(audioService.getAudioTranscription)
      .mockRejectedValueOnce(new ApiError('No transcription job found', 404))
      .mockResolvedValueOnce(
        makeJob({
          status: 'COMPLETED',
          detected_language: 'hi-IN',
          transcript_text: 'Thoda sa jeera aur andaaz se namak daalna.',
          completed_at: '2026-12-17T00:01:00Z',
        })
      );
    vi.mocked(audioService.startAudioTranscription).mockResolvedValueOnce(
      makeJob({ status: 'IN_PROGRESS', language_code: 'hi-IN' })
    );

    render(
      <AudioTranscriptionPanel
        audioId="aud-1"
        defaultSpokenLanguage="Hinglish"
        pollIntervalMs={50}
        onTranscriptCompleted={onCompleted}
      />
    );

    const generateButton = await screen.findByRole('button', {
      name: /generate transcript/i,
    });
    expect(generateButton).toBeDisabled();

    const languageSelect = screen.getByLabelText(/transcription language/i);
    await user.selectOptions(languageSelect, 'hi-IN');
    expect(generateButton).toBeEnabled();

    await user.click(generateButton);

    expect(audioService.startAudioTranscription).toHaveBeenCalledWith('aud-1', {
      language_code: 'hi-IN',
    });
    expect(await screen.findByText(/transcription in progress/i)).toBeInTheDocument();

    expect(
      await screen.findByText('Thoda sa jeera aur andaaz se namak daalna.')
    ).toBeInTheDocument();
    expect(screen.getByText(/transcript ready \(hi-in\)/i)).toBeInTheDocument();
    expect(onCompleted).toHaveBeenCalledTimes(1);
  });

  it('handles transcription job failure and supports retrying', async () => {
    const user = userEvent.setup();
    vi.mocked(audioService.getAudioTranscription)
      .mockResolvedValueOnce(
        makeJob({
          status: 'FAILED',
          language_code: 'en-IN',
          error_message: 'Media format rejected by Transcribe.',
        })
      )
      .mockResolvedValueOnce(
        makeJob({
          job_id: 'job-2',
          status: 'COMPLETED',
          language_code: 'en-IN',
          detected_language: 'en-IN',
          transcript_text: 'Add a pinch of turmeric as needed.',
        })
      );
    vi.mocked(audioService.startAudioTranscription).mockResolvedValueOnce(
      makeJob({ job_id: 'job-2', status: 'PENDING', language_code: 'en-IN' })
    );

    render(
      <AudioTranscriptionPanel
        audioId="aud-1"
        defaultSpokenLanguage="English"
        pollIntervalMs={50}
      />
    );

    expect(await screen.findByText(/transcription job failed/i)).toBeInTheDocument();
    expect(screen.getByText('Media format rejected by Transcribe.')).toBeInTheDocument();

    const retryButton = screen.getByRole('button', { name: /retry transcription/i });
    await user.click(retryButton);

    expect(audioService.startAudioTranscription).toHaveBeenCalledWith('aud-1', {
      language_code: 'en-IN',
    });
    expect(
      await screen.findByText('Add a pinch of turmeric as needed.')
    ).toBeInTheDocument();
  });

  it('surfaces 503 missing AWS configuration without fabricating success', async () => {
    const user = userEvent.setup();
    vi.mocked(audioService.getAudioTranscription).mockRejectedValueOnce(
      new ApiError('Not found', 404)
    );
    vi.mocked(audioService.startAudioTranscription).mockRejectedValueOnce(
      new ApiError('Amazon Transcribe is not configured.', 503)
    );

    render(<AudioTranscriptionPanel audioId="aud-1" defaultSpokenLanguage="Hindi" />);

    const generateButton = await screen.findByRole('button', {
      name: /generate transcript/i,
    });
    await user.click(generateButton);

    await waitFor(() => {
      expect(
        screen.getByText(/amazon transcribe is not configured on the backend/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByText(/transcript ready/i)).not.toBeInTheDocument();
  });
});

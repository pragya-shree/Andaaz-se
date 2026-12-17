import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/services/api';
import {
  confirmAudioUpload,
  extractRecipeFromAudio,
  getAudioExtraction,
  getAudioPlaybackUrl,
  getAudioTranscription,
  requestAudioUploadUrl,
  startAudioTranscription,
  uploadAndConfirmRecipeAudio,
} from '@/services/audioService';
import { clearDevSession, setActiveDevUserId } from '@/services/devAuth';

function makeJsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('audioService', () => {
  beforeEach(() => {
    clearDevSession();
    setActiveDevUserId('user-dev-1');
    vi.restoreAllMocks();
  });

  it('requests upload URL with exact payload and auth header', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makeJsonResponse({
        audio_id: 'aud-1',
        upload_url: 'https://s3.example.com/presigned-put',
        method: 'PUT',
        required_headers: { 'Content-Type': 'audio/mpeg' },
        expires_in_seconds: 300,
        status: 'PENDING',
      })
    );

    const res = await requestAudioUploadUrl({
      family_id: 'fam-1',
      recipe_id: 'rec-1',
      filename: 'kali_dal.mp3',
      content_type: 'audio/mpeg',
      size_bytes: 2048,
    });

    expect(res.audio_id).toBe('aud-1');
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(/\/audio\/upload-url$/),
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          'X-Dev-User-Id': 'user-dev-1',
          'Content-Type': 'application/json',
        }),
        body: JSON.stringify({
          family_id: 'fam-1',
          recipe_id: 'rec-1',
          filename: 'kali_dal.mp3',
          content_type: 'audio/mpeg',
          size_bytes: 2048,
        }),
      })
    );
  });

  it('completes upload-url -> direct S3 PUT -> confirm workflow without progress XHR mock', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        makeJsonResponse({
          audio_id: 'aud-2',
          upload_url: 'https://s3.example.com/presigned-put-2',
          method: 'PUT',
          required_headers: { 'Content-Type': 'audio/mpeg' },
          expires_in_seconds: 300,
          status: 'PENDING',
        })
      )
      .mockResolvedValueOnce(new Response(null, { status: 200 }))
      .mockResolvedValueOnce(
        makeJsonResponse({
          audio_id: 'aud-2',
          family_id: 'fam-1',
          uploader_id: 'user-dev-1',
          recipe_id: 'rec-1',
          original_filename: 'chai.mp3',
          content_type: 'audio/mpeg',
          declared_size_bytes: 11,
          verified_size_bytes: 11,
          status: 'CONFIRMED',
          created_at: '2026-12-17T00:00:00Z',
          confirmed_at: '2026-12-17T00:00:05Z',
        })
      );

    const file = new File(['hello audio'], 'chai.mp3', { type: 'audio/mpeg' });
    const confirmed = await uploadAndConfirmRecipeAudio({
      familyId: 'fam-1',
      recipeId: 'rec-1',
      file,
    });

    expect(confirmed.status).toBe('CONFIRMED');
    expect(confirmed.verified_size_bytes).toBe(11);
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      'https://s3.example.com/presigned-put-2',
      expect.objectContaining({
        method: 'PUT',
        headers: { 'Content-Type': 'audio/mpeg' },
        body: file,
      })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      expect.stringMatching(/\/audio\/confirm$/),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ audio_id: 'aud-2', recipe_id: 'rec-1' }),
      })
    );
  });

  it('surfaces 503 when S3 is unconfigured and rejects failed direct uploads without confirming', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makeJsonResponse(
        {
          detail: 'Amazon S3 audio storage is not configured (S3_AUDIO_BUCKET is unset).',
        },
        503
      )
    );

    const file = new File(['audio'], 'test.mp3', { type: 'audio/mpeg' });
    await expect(
      uploadAndConfirmRecipeAudio({ familyId: 'fam-1', file })
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 503,
      message: 'Amazon S3 audio storage is not configured (S3_AUDIO_BUCKET is unset).',
    });

    // Direct S3 failure must NOT call /audio/confirm
    vi.restoreAllMocks();
    const fetchMock2 = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        makeJsonResponse({
          audio_id: 'aud-3',
          upload_url: 'https://s3.example.com/presigned-put-3',
          method: 'PUT',
          required_headers: { 'Content-Type': 'audio/mpeg' },
          expires_in_seconds: 300,
          status: 'PENDING',
        })
      )
      .mockResolvedValueOnce(new Response(null, { status: 403 }));

    await expect(
      uploadAndConfirmRecipeAudio({ familyId: 'fam-1', file })
    ).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock2).toHaveBeenCalledTimes(2);
  });

  it('fetches playback URL for confirmed recording and sends confirm payload', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        makeJsonResponse({
          audio_id: 'aud-9',
          playback_url: 'https://s3.example.com/presigned-get',
          expires_in_seconds: 300,
          content_type: 'audio/mp4',
        })
      )
      .mockResolvedValueOnce(
        makeJsonResponse({
          audio_id: 'aud-9',
          status: 'CONFIRMED',
        })
      );

    const playback = await getAudioPlaybackUrl('aud-9');
    expect(playback.playback_url).toBe('https://s3.example.com/presigned-get');
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      expect.stringMatching(/\/audio\/aud-9\/playback-url$/),
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({ 'X-Dev-User-Id': 'user-dev-1' }),
      })
    );

    await confirmAudioUpload({ audio_id: 'aud-9' });
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      expect.stringMatching(/\/audio\/confirm$/),
      expect.objectContaining({ method: 'POST' })
    );
  });

  it('starts and polls audio transcription with explicit language code', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        makeJsonResponse({
          job_id: 'job-1',
          audio_id: 'aud-9',
          status: 'IN_PROGRESS',
          language_code: 'hi-IN',
        }, 202)
      )
      .mockResolvedValueOnce(
        makeJsonResponse({
          job_id: 'job-1',
          audio_id: 'aud-9',
          status: 'COMPLETED',
          language_code: 'hi-IN',
          detected_language: 'hi-IN',
          transcript_text: 'Andaaz se namak daaliye.',
        })
      );

    const started = await startAudioTranscription('aud-9', { language_code: 'hi-IN' });
    expect(started.status).toBe('IN_PROGRESS');
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      expect.stringMatching(/\/audio\/aud-9\/transcribe$/),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ language_code: 'hi-IN' }),
      })
    );

    const polled = await getAudioTranscription('aud-9');
    expect(polled.status).toBe('COMPLETED');
    expect(polled.transcript_text).toBe('Andaaz se namak daaliye.');
  });

  it('triggers and retrieves Bedrock recipe extraction', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        makeJsonResponse({
          extraction_id: 'ext-1',
          audio_id: 'aud-9',
          status: 'COMPLETED',
          requires_human_review: true,
        })
      )
      .mockResolvedValueOnce(
        makeJsonResponse({
          extraction_id: 'ext-1',
          audio_id: 'aud-9',
          status: 'COMPLETED',
          requires_human_review: true,
        })
      );

    const created = await extractRecipeFromAudio('aud-9');
    expect(created.requires_human_review).toBe(true);
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      expect.stringMatching(/\/audio\/aud-9\/extract-recipe$/),
      expect.objectContaining({ method: 'POST' })
    );

    const fetched = await getAudioExtraction('aud-9');
    expect(fetched.extraction_id).toBe('ext-1');
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      expect.stringMatching(/\/audio\/aud-9\/extraction$/),
      expect.objectContaining({ method: 'GET' })
    );
  });
});

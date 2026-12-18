import { ApiError, apiClient, ApiRequestOptions } from '@/services/api';
import {
  AudioConfirmRequest,
  AudioPlaybackUrlResponse,
  AudioRecordingResponse,
  AudioTranscribeRequest,
  AudioUploadUrlRequest,
  AudioUploadUrlResponse,
  DirectAudioRecipeExtractionResponse,
  RecipeExtractionJobResponse,
  TranscriptionJobResponse,
} from '@/types/api';

export interface UploadProgressInfo {
  loaded: number;
  total: number;
  percent: number;
}

export function requestAudioUploadUrl(
  payload: AudioUploadUrlRequest,
  options?: ApiRequestOptions
): Promise<AudioUploadUrlResponse> {
  return apiClient.post<AudioUploadUrlResponse>('/audio/upload-url', payload, options);
}

export function uploadAudioFileDirect(
  uploadTarget: AudioUploadUrlResponse,
  file: Blob,
  onProgress?: (progress: UploadProgressInfo) => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    if (typeof XMLHttpRequest !== 'undefined' && onProgress) {
      const xhr = new XMLHttpRequest();
      xhr.open(uploadTarget.method || 'PUT', uploadTarget.upload_url, true);

      Object.entries(uploadTarget.required_headers).forEach(([key, value]) => {
        xhr.setRequestHeader(key, value);
      });

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress({
            loaded: event.loaded,
            total: event.total,
            percent: Math.round((event.loaded / event.total) * 100),
          });
        }
      };

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve();
        } else {
          reject(
            new ApiError(
              `Direct S3 audio upload failed with status ${xhr.status}.`,
              xhr.status
            )
          );
        }
      };

      xhr.onerror = () => {
        reject(new ApiError('Network error during direct S3 audio upload.', 0));
      };

      xhr.send(file);
      return;
    }

    fetch(uploadTarget.upload_url, {
      method: uploadTarget.method || 'PUT',
      headers: uploadTarget.required_headers,
      body: file,
    })
      .then((res) => {
        if (!res.ok) {
          throw new ApiError(
            `Direct S3 audio upload failed with status ${res.status}.`,
            res.status
          );
        }
        onProgress?.({ loaded: file.size, total: file.size, percent: 100 });
        resolve();
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError) {
          reject(err);
        } else {
          reject(new ApiError('Network error during direct S3 audio upload.', 0));
        }
      });
  });
}

export function confirmAudioUpload(
  payload: AudioConfirmRequest,
  options?: ApiRequestOptions
): Promise<AudioRecordingResponse> {
  return apiClient.post<AudioRecordingResponse>('/audio/confirm', payload, options);
}

export function getAudioPlaybackUrl(
  audioId: string,
  options?: ApiRequestOptions
): Promise<AudioPlaybackUrlResponse> {
  return apiClient.get<AudioPlaybackUrlResponse>(
    `/audio/${encodeURIComponent(audioId)}/playback-url`,
    options
  );
}

export function startAudioTranscription(
  audioId: string,
  payload: AudioTranscribeRequest,
  options?: ApiRequestOptions
): Promise<TranscriptionJobResponse> {
  return apiClient.post<TranscriptionJobResponse>(
    `/audio/${encodeURIComponent(audioId)}/transcribe`,
    payload,
    options
  );
}

export function getAudioTranscription(
  audioId: string,
  options?: ApiRequestOptions
): Promise<TranscriptionJobResponse> {
  return apiClient.get<TranscriptionJobResponse>(
    `/audio/${encodeURIComponent(audioId)}/transcription`,
    options
  );
}

export function extractRecipeFromAudio(
  audioId: string,
  options?: ApiRequestOptions & { asyncJob?: boolean }
): Promise<RecipeExtractionJobResponse> {
  const query = options?.asyncJob ? '?async_job=true' : '';
  return apiClient.post<RecipeExtractionJobResponse>(
    `/audio/${encodeURIComponent(audioId)}/extract-recipe${query}`,
    undefined,
    options
  );
}

export function getAudioExtraction(
  audioId: string,
  options?: ApiRequestOptions
): Promise<RecipeExtractionJobResponse> {
  return apiClient.get<RecipeExtractionJobResponse>(
    `/audio/${encodeURIComponent(audioId)}/extraction`,
    options
  );
}

export async function uploadAndConfirmRecipeAudio(params: {
  familyId: string;
  recipeId?: string;
  file: File;
  onProgress?: (progress: UploadProgressInfo) => void;
}): Promise<AudioRecordingResponse> {
  const uploadTarget = await requestAudioUploadUrl({
    family_id: params.familyId,
    recipe_id: params.recipeId,
    filename: params.file.name,
    content_type: params.file.type || 'application/octet-stream',
    size_bytes: params.file.size,
  });

  await uploadAudioFileDirect(uploadTarget, params.file, params.onProgress);

  return confirmAudioUpload({
    audio_id: uploadTarget.audio_id,
    recipe_id: params.recipeId,
  });
}

export function extractRecipeDirectlyFromAudio(
  params: {
    familyId: string;
    language: string;
    file: File;
  },
  options?: ApiRequestOptions
): Promise<DirectAudioRecipeExtractionResponse> {
  const formData = new FormData();
  formData.append('family_id', params.familyId);
  formData.append('language', params.language);
  formData.append('audio_file', params.file, params.file.name || 'recipe-recording.webm');
  return apiClient.post<DirectAudioRecipeExtractionResponse>(
    '/audio/extract-direct',
    formData,
    options
  );
}

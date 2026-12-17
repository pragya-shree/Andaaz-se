const ALLOWED_MIME_EXTENSIONS: Record<string, string> = {
  'audio/mpeg': '.mp3',
  'audio/mp3': '.mp3',
  'audio/mp4': '.m4a',
  'audio/m4a': '.m4a',
  'audio/x-m4a': '.m4a',
  'audio/wav': '.wav',
  'audio/x-wav': '.wav',
  'audio/ogg': '.ogg',
  'audio/webm': '.webm',
};

const EXTENSION_TO_MIME: Record<string, string> = {
  '.mp3': 'audio/mpeg',
  '.m4a': 'audio/mp4',
  '.mp4': 'audio/mp4',
  '.wav': 'audio/wav',
  '.ogg': 'audio/ogg',
  '.webm': 'audio/webm',
};

const PREFERRED_RECORDER_MIME_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
  'audio/ogg',
];

export function normalizeAudioMimeType(
  rawMimeType: string | undefined | null,
  filename?: string
): string {
  const base = (rawMimeType ?? '').split(';', 1)[0].trim().toLowerCase();
  if (base in ALLOWED_MIME_EXTENSIONS) {
    return base;
  }
  if (base === 'audio/aac') {
    return 'audio/mp4';
  }
  if (filename) {
    const dotIndex = filename.lastIndexOf('.');
    if (dotIndex >= 0) {
      const ext = filename.slice(dotIndex).toLowerCase();
      if (ext in EXTENSION_TO_MIME) {
        return EXTENSION_TO_MIME[ext];
      }
    }
  }
  return 'audio/webm';
}

export function pickSupportedRecorderMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return undefined;
  }
  return PREFERRED_RECORDER_MIME_TYPES.find((candidate) => MediaRecorder.isTypeSupported(candidate));
}

export function buildRecordedAudioFile(
  chunks: Blob[],
  mimeTypeHint?: string,
  recipeTitle?: string
): File {
  const firstChunkType = chunks.find((chunk) => chunk.type)?.type;
  const normalizedMime = normalizeAudioMimeType(mimeTypeHint || firstChunkType);
  const extension = ALLOWED_MIME_EXTENSIONS[normalizedMime] ?? '.webm';
  const safeBaseName = (recipeTitle ?? '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9-_]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40);
  const filename = `${safeBaseName || 'family-recipe-recording'}${extension}`;
  const blob = new Blob(chunks, { type: normalizedMime });
  return new File([blob], filename, { type: normalizedMime });
}

export function prepareAudioFileForUpload(file: File): File {
  const normalizedMime = normalizeAudioMimeType(file.type, file.name);
  if (file.type === normalizedMime) {
    return file;
  }
  // Normalize MIME metadata without altering the original audio bytes.
  return new File([file], file.name, {
    type: normalizedMime,
    lastModified: file.lastModified,
  });
}

export function extractAudioIdFromReference(
  audioReference: string | null | undefined
): string | null {
  if (!audioReference) {
    return null;
  }
  const trimmed = audioReference.trim();
  if (!trimmed.startsWith('audio://')) {
    return null;
  }
  const audioId = trimmed.slice('audio://'.length).trim();
  return audioId.length > 0 ? audioId : null;
}

export function formatRecordingDuration(totalSeconds: number): string {
  const safeSeconds = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safeSeconds / 60)
    .toString()
    .padStart(2, '0');
  const secs = (safeSeconds % 60).toString().padStart(2, '0');
  return `${mins}:${secs}`;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  buildRecordedAudioFile,
  pickSupportedRecorderMimeType,
} from '@/services/audioHelpers';

export type RecordingStatus = 'IDLE' | 'RECORDING' | 'PAUSED' | 'COMPLETED';

export type MicrophonePermissionState = 'prompt' | 'granted' | 'denied' | 'unavailable';

export interface UseAudioRecorderResult {
  isSupported: boolean;
  status: RecordingStatus;
  permissionState: MicrophonePermissionState;
  durationSeconds: number;
  recordedFile: File | null;
  previewUrl: string | null;
  error: string | null;
  startRecording: (recipeTitleHint?: string) => Promise<void>;
  pauseRecording: () => void;
  resumeRecording: () => void;
  stopRecording: () => void;
  resetRecording: () => void;
}

function getBrowserMediaRecorderSupport(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof MediaRecorder !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    typeof navigator.mediaDevices?.getUserMedia === 'function'
  );
}

function describeMicrophoneError(err: unknown): {
  permission: MicrophonePermissionState;
  message: string;
} {
  if (err && typeof err === 'object' && 'name' in err) {
    const errorName = String((err as { name?: unknown }).name ?? '');
    if (errorName === 'NotAllowedError' || errorName === 'PermissionDeniedError') {
      return {
        permission: 'denied',
        message:
          'Microphone permission was denied. Allow microphone access in your browser or upload an audio file instead.',
      };
    }
    if (errorName === 'NotFoundError' || errorName === 'DevicesNotFoundError') {
      return {
        permission: 'unavailable',
        message:
          'No microphone was found on this device. Connect a microphone or upload an existing recording.',
      };
    }
    if (errorName === 'NotReadableError' || errorName === 'TrackStartError') {
      return {
        permission: 'unavailable',
        message:
          'Your microphone is busy or unavailable to the browser. Close other recording apps and try again.',
      };
    }
  }

  return {
    permission: 'unavailable',
    message:
      err instanceof Error && err.message
        ? err.message
        : 'Unable to access the microphone. You can still upload a pre-recorded audio file.',
  };
}

export function useAudioRecorder(): UseAudioRecorderResult {
  const isSupported = getBrowserMediaRecorderSupport();
  const [status, setStatus] = useState<RecordingStatus>('IDLE');
  const [permissionState, setPermissionState] = useState<MicrophonePermissionState>(
    isSupported ? 'prompt' : 'unavailable'
  );
  const [durationSeconds, setDurationSeconds] = useState(0);
  const [recordedFile, setRecordedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const titleHintRef = useRef<string>('');
  const isDiscardingRef = useRef(false);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const stopStreamTracks = useCallback(() => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
  }, []);

  const revokePreviewUrl = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setPreviewUrl(null);
  }, []);

  const releaseRecorderResources = useCallback(
    (discardOutput: boolean) => {
      clearTimer();
      isDiscardingRef.current = discardOutput;
      const recorder = recorderRef.current;
      if (recorder) {
        recorder.ondataavailable = null;
        recorder.onstop = null;
        recorder.onerror = null;
        if (recorder.state !== 'inactive') {
          try {
            recorder.stop();
          } catch {
            // Ignore recorder stop errors during cleanup.
          }
        }
        recorderRef.current = null;
      }
      stopStreamTracks();
      chunksRef.current = [];
    },
    [clearTimer, stopStreamTracks]
  );

  useEffect(() => {
    return () => {
      releaseRecorderResources(true);
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
    };
  }, [releaseRecorderResources]);

  const startTimer = useCallback(() => {
    clearTimer();
    timerRef.current = window.setInterval(() => {
      setDurationSeconds((prev) => prev + 1);
    }, 1000);
  }, [clearTimer]);

  const startRecording = useCallback(
    async (recipeTitleHint?: string) => {
      setError(null);
      if (!getBrowserMediaRecorderSupport()) {
        setPermissionState('unavailable');
        setError(
          'Live microphone recording is not supported in this browser. Please upload an audio file instead.'
        );
        return;
      }

      releaseRecorderResources(true);
      revokePreviewUrl();
      setRecordedFile(null);
      setDurationSeconds(0);
      titleHintRef.current = recipeTitleHint ?? '';
      isDiscardingRef.current = false;

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        const mapped = describeMicrophoneError(err);
        setPermissionState(mapped.permission);
        setError(mapped.message);
        setStatus('IDLE');
        return;
      }

      setPermissionState('granted');
      streamRef.current = stream;

      try {
        const preferredMimeType = pickSupportedRecorderMimeType();
        const recorder = preferredMimeType
          ? new MediaRecorder(stream, { mimeType: preferredMimeType })
          : new MediaRecorder(stream);

        recorderRef.current = recorder;
        chunksRef.current = [];

        recorder.ondataavailable = (event: BlobEvent) => {
          if (event.data && event.data.size > 0) {
            chunksRef.current.push(event.data);
          }
        };

        recorder.onerror = () => {
          clearTimer();
          stopStreamTracks();
          recorderRef.current = null;
          setError('Recording encountered an unexpected browser audio error.');
          setStatus('IDLE');
        };

        recorder.onstop = () => {
          clearTimer();
          stopStreamTracks();
          recorderRef.current = null;

          if (isDiscardingRef.current) {
            chunksRef.current = [];
            return;
          }

          if (chunksRef.current.length === 0) {
            setError(
              'No audio was captured. Please check your microphone and record for at least a second.'
            );
            setStatus('IDLE');
            return;
          }

          const file = buildRecordedAudioFile(
            chunksRef.current,
            recorder.mimeType || preferredMimeType,
            titleHintRef.current
          );
          chunksRef.current = [];

          if (file.size === 0) {
            setError('Recorded audio is empty. Please try recording again.');
            setStatus('IDLE');
            return;
          }

          const nextUrl = URL.createObjectURL(file);
          previewUrlRef.current = nextUrl;
          setRecordedFile(file);
          setPreviewUrl(nextUrl);
          setStatus('COMPLETED');
        };

        recorder.start(250);
        setStatus('RECORDING');
        startTimer();
      } catch (err) {
        stopStreamTracks();
        recorderRef.current = null;
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to start the browser audio recorder.'
        );
        setStatus('IDLE');
      }
    },
    [clearTimer, releaseRecorderResources, revokePreviewUrl, startTimer, stopStreamTracks]
  );

  const pauseRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state !== 'recording') {
      return;
    }
    recorder.pause();
    clearTimer();
    setStatus('PAUSED');
  }, [clearTimer]);

  const resumeRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state !== 'paused') {
      return;
    }
    recorder.resume();
    startTimer();
    setStatus('RECORDING');
  }, [startTimer]);

  const stopRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (!recorder) {
      return;
    }
    clearTimer();
    if (recorder.state !== 'inactive') {
      recorder.stop();
    } else {
      stopStreamTracks();
    }
  }, [clearTimer, stopStreamTracks]);

  const resetRecording = useCallback(() => {
    releaseRecorderResources(true);
    revokePreviewUrl();
    setRecordedFile(null);
    setDurationSeconds(0);
    setError(null);
    setStatus('IDLE');
  }, [releaseRecorderResources, revokePreviewUrl]);

  return {
    isSupported,
    status,
    permissionState,
    durationSeconds,
    recordedFile,
    previewUrl,
    error,
    startRecording,
    pauseRecording,
    resumeRecording,
    stopRecording,
    resetRecording,
  };
}

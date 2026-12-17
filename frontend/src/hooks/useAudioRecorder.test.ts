import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAudioRecorder } from '@/hooks/useAudioRecorder';

interface MockMediaRecorderInstance {
  state: 'inactive' | 'recording' | 'paused';
  mimeType: string;
  ondataavailable: ((event: BlobEvent) => void) | null;
  onstop: (() => void) | null;
  onerror: ((event: Event) => void) | null;
  start: ReturnType<typeof vi.fn>;
  pause: ReturnType<typeof vi.fn>;
  resume: ReturnType<typeof vi.fn>;
  stop: ReturnType<typeof vi.fn>;
}

describe('useAudioRecorder', () => {
  const originalMediaRecorder = globalThis.MediaRecorder;
  const originalMediaDevices = navigator.mediaDevices;
  const originalCreateObjectUrl = URL.createObjectURL;
  const originalRevokeObjectUrl = URL.revokeObjectURL;

  let stopTrackMock: ReturnType<typeof vi.fn>;
  let getUserMediaMock: ReturnType<typeof vi.fn>;
  let latestRecorder: MockMediaRecorderInstance | null = null;

  beforeEach(() => {
    vi.useFakeTimers();
    stopTrackMock = vi.fn();
    getUserMediaMock = vi.fn().mockResolvedValue({
      getTracks: () => [{ stop: stopTrackMock }],
    });
    latestRecorder = null;

    class FakeMediaRecorder implements MockMediaRecorderInstance {
      static isTypeSupported = vi.fn((type: string) => type.startsWith('audio/webm'));

      state: 'inactive' | 'recording' | 'paused' = 'inactive';
      mimeType: string;
      ondataavailable: ((event: BlobEvent) => void) | null = null;
      onstop: (() => void) | null = null;
      onerror: ((event: Event) => void) | null = null;

      constructor(_stream: MediaStream, options?: MediaRecorderOptions) {
        this.mimeType = options?.mimeType ?? 'audio/webm;codecs=opus';
        latestRecorder = this;
      }

      start = vi.fn(() => {
        this.state = 'recording';
      });

      pause = vi.fn(() => {
        this.state = 'paused';
      });

      resume = vi.fn(() => {
        this.state = 'recording';
      });

      stop = vi.fn(() => {
        this.state = 'inactive';
        this.ondataavailable?.({
          data: new Blob(['recorded-audio-bytes'], { type: 'audio/webm;codecs=opus' }),
        } as BlobEvent);
        this.onstop?.();
      });
    }

    Object.defineProperty(globalThis, 'MediaRecorder', {
      configurable: true,
      writable: true,
      value: FakeMediaRecorder,
    });
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });

    URL.createObjectURL = vi.fn(() => 'blob:mock-preview-1');
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(globalThis, 'MediaRecorder', {
      configurable: true,
      writable: true,
      value: originalMediaRecorder,
    });
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: originalMediaDevices,
    });
    URL.createObjectURL = originalCreateObjectUrl;
    URL.revokeObjectURL = originalRevokeObjectUrl;
    vi.restoreAllMocks();
  });

  it('reports unsupported browsers cleanly when MediaRecorder is missing', async () => {
    Object.defineProperty(globalThis, 'MediaRecorder', {
      configurable: true,
      writable: true,
      value: undefined,
    });

    const { result } = renderHook(() => useAudioRecorder());

    expect(result.current.isSupported).toBe(false);
    expect(result.current.permissionState).toBe('unavailable');
    expect(getUserMediaMock).not.toHaveBeenCalled();

    await act(async () => {
      await result.current.startRecording();
    });

    expect(result.current.error).toMatch(/not supported/i);
    expect(result.current.status).toBe('IDLE');
  });

  it('requests microphone permission only on start and handles denied permission', async () => {
    const deniedError = new DOMException('Permission denied', 'NotAllowedError');
    getUserMediaMock.mockRejectedValueOnce(deniedError);

    const { result } = renderHook(() => useAudioRecorder());
    expect(getUserMediaMock).not.toHaveBeenCalled();

    await act(async () => {
      await result.current.startRecording();
    });

    expect(getUserMediaMock).toHaveBeenCalledTimes(1);
    expect(result.current.permissionState).toBe('denied');
    expect(result.current.error).toMatch(/permission was denied/i);
    expect(result.current.status).toBe('IDLE');
  });

  it('handles unavailable microphone devices', async () => {
    const notFound = new DOMException('No mic', 'NotFoundError');
    getUserMediaMock.mockRejectedValueOnce(notFound);

    const { result } = renderHook(() => useAudioRecorder());

    await act(async () => {
      await result.current.startRecording();
    });

    expect(result.current.permissionState).toBe('unavailable');
    expect(result.current.error).toMatch(/no microphone was found/i);
  });

  it('supports start, pause, resume, stop, reset and releases tracks and preview URLs', async () => {
    const { result, unmount } = renderHook(() => useAudioRecorder());

    await act(async () => {
      await result.current.startRecording('Dadi Kali Dal');
    });

    expect(result.current.status).toBe('RECORDING');
    expect(result.current.permissionState).toBe('granted');

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(result.current.durationSeconds).toBe(3);

    act(() => {
      result.current.pauseRecording();
    });
    expect(result.current.status).toBe('PAUSED');
    expect(latestRecorder?.pause).toHaveBeenCalledTimes(1);

    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(result.current.durationSeconds).toBe(3);

    act(() => {
      result.current.resumeRecording();
    });
    expect(result.current.status).toBe('RECORDING');
    expect(latestRecorder?.resume).toHaveBeenCalledTimes(1);

    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(result.current.durationSeconds).toBe(5);

    act(() => {
      result.current.stopRecording();
    });

    expect(result.current.status).toBe('COMPLETED');
    expect(stopTrackMock).toHaveBeenCalledTimes(1);
    expect(result.current.recordedFile).not.toBeNull();
    expect(result.current.recordedFile?.name).toBe('dadi-kali-dal.webm');
    expect(result.current.recordedFile?.type).toBe('audio/webm');
    expect(result.current.previewUrl).toBe('blob:mock-preview-1');

    act(() => {
      result.current.resetRecording();
    });

    expect(result.current.status).toBe('IDLE');
    expect(result.current.recordedFile).toBeNull();
    expect(result.current.previewUrl).toBeNull();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-preview-1');

    unmount();
    expect(stopTrackMock).toHaveBeenCalled();
  });

  it('cleans up active stream and recorder on unmount during recording', async () => {
    const { result, unmount } = renderHook(() => useAudioRecorder());

    await act(async () => {
      await result.current.startRecording();
    });
    expect(result.current.status).toBe('RECORDING');

    unmount();
    expect(stopTrackMock).toHaveBeenCalledTimes(1);
  });
});

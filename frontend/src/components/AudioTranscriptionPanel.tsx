import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileText,
  Languages,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { CertaintyBadge } from '@/components/CertaintyBadge';
import { Button } from '@/components/ui/Button';
import { ApiError } from '@/services/api';
import {
  extractRecipeFromAudio,
  getAudioExtraction,
  getAudioTranscription,
  startAudioTranscription,
} from '@/services/audioService';
import {
  RecipeExtractionJobResponse,
  TranscribeLanguageCode,
  TranscriptionJobResponse,
} from '@/types/api';

const TRANSCRIBE_LOCALE_OPTIONS: Array<{
  value: TranscribeLanguageCode;
  label: string;
}> = [
  { value: 'hi-IN', label: 'Hindi (hi-IN)' },
  { value: 'en-IN', label: 'English — India (en-IN)' },
  { value: 'en-US', label: 'English — US (en-US)' },
  { value: 'en-GB', label: 'English — UK (en-GB)' },
];

const DEFAULT_POLL_INTERVAL_MS = 2500;

export function suggestTranscribeLocale(
  spokenLanguage?: string | null
): TranscribeLanguageCode | '' {
  if (spokenLanguage === 'Hindi') {
    return 'hi-IN';
  }
  if (spokenLanguage === 'English') {
    return 'en-IN';
  }
  // Hinglish mixes languages; keep selection explicit rather than guessing silently.
  return '';
}

function formatTranscriptionError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) {
      return err.detail || 'Too many transcription requests. Please wait a moment and try again.';
    }
    if (err.status === 503) {
      return 'Amazon Transcribe is not configured on the backend (requires S3_AUDIO_BUCKET and AWS credentials).';
    }
    if (err.status === 409) {
      return err.detail || 'A transcription job is already active or audio is not confirmed yet.';
    }
    if (err.status === 403) {
      return err.detail || 'You do not have permission to transcribe this audio recording.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'Unable to communicate with the transcription service.';
}

function formatExtractionError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) {
      return err.detail || 'Too many recipe extraction requests. Please wait a moment and try again.';
    }
    if (err.status === 503) {
      return 'Amazon Bedrock recipe extraction is not configured on the backend (requires BEDROCK_MODEL_ID and AWS credentials).';
    }
    if (err.status === 409) {
      return err.detail || 'Recipe extraction cannot run right now for this recording.';
    }
    if (err.status === 403) {
      return err.detail || 'You do not have permission to extract a recipe draft from this recording.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'Unable to extract recipe draft from transcript.';
}

interface AudioTranscriptionPanelProps {
  audioId: string;
  defaultSpokenLanguage?: string | null;
  canStartTranscription?: boolean;
  pollIntervalMs?: number;
  onTranscriptCompleted?: (job: TranscriptionJobResponse) => void;
  onExtractionCompleted?: (extraction: RecipeExtractionJobResponse) => void;
  onManualEditRequested?: () => void;
}

export function AudioTranscriptionPanel({
  audioId,
  defaultSpokenLanguage,
  canStartTranscription = true,
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  onTranscriptCompleted,
  onExtractionCompleted,
  onManualEditRequested,
}: AudioTranscriptionPanelProps) {
  const [selectedLanguage, setSelectedLanguage] = useState<TranscribeLanguageCode | ''>(() =>
    suggestTranscribeLocale(defaultSpokenLanguage)
  );
  const [job, setJob] = useState<TranscriptionJobResponse | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const completedNotifiedRef = useRef<string | null>(null);
  const extractionNotifiedRef = useRef<string | null>(null);

  const [extraction, setExtraction] = useState<RecipeExtractionJobResponse | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractionError, setExtractionError] = useState<string | null>(null);
  const onTranscriptCompletedRef = useRef(onTranscriptCompleted);
  const onExtractionCompletedRef = useRef(onExtractionCompleted);

  useEffect(() => {
    onTranscriptCompletedRef.current = onTranscriptCompleted;
  }, [onTranscriptCompleted]);

  useEffect(() => {
    onExtractionCompletedRef.current = onExtractionCompleted;
  }, [onExtractionCompleted]);

  useEffect(() => {
    setSelectedLanguage(suggestTranscribeLocale(defaultSpokenLanguage));
  }, [defaultSpokenLanguage, audioId]);

  const fetchExistingExtraction = useCallback(async () => {
    if (typeof getAudioExtraction !== 'function') {
      return;
    }
    try {
      const existing = await getAudioExtraction(audioId);
      setExtraction(existing);
      setExtractionError(null);
      if (
        existing.status === 'COMPLETED' &&
        extractionNotifiedRef.current !== existing.extraction_id
      ) {
        extractionNotifiedRef.current = existing.extraction_id;
        onExtractionCompletedRef.current?.(existing);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setExtraction(null);
      }
    }
  }, [audioId]);

  const fetchCurrentStatus = useCallback(
    async (isBackgroundPoll: boolean) => {
      if (isBackgroundPoll) {
        setPolling(true);
      }
      try {
        const result = await getAudioTranscription(audioId);
        setJob(result);
        setError(null);
        if (result.status === 'COMPLETED') {
          if (completedNotifiedRef.current !== result.job_id) {
            completedNotifiedRef.current = result.job_id;
            onTranscriptCompletedRef.current?.(result);
          }
          void fetchExistingExtraction();
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setJob(null);
          setError(null);
        } else {
          setError(formatTranscriptionError(err));
        }
      } finally {
        setInitialLoading(false);
        setPolling(false);
      }
    },
    [audioId, fetchExistingExtraction]
  );

  useEffect(() => {
    completedNotifiedRef.current = null;
    extractionNotifiedRef.current = null;
    setExtraction(null);
    setExtractionError(null);
    setInitialLoading(true);
    setError(null);
    void fetchCurrentStatus(false);
  }, [audioId, fetchCurrentStatus]);

  useEffect(() => {
    if (!job || (job.status !== 'PENDING' && job.status !== 'IN_PROGRESS')) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchCurrentStatus(true);
    }, pollIntervalMs);
    return () => {
      window.clearInterval(timer);
    };
  }, [job, pollIntervalMs, fetchCurrentStatus]);

  useEffect(() => {
    if (!extraction || (extraction.status !== 'PENDING' && extraction.status !== 'IN_PROGRESS')) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchExistingExtraction();
    }, pollIntervalMs);
    return () => {
      window.clearInterval(timer);
    };
  }, [extraction, pollIntervalMs, fetchExistingExtraction]);

  const handleStartTranscription = async () => {
    if (!selectedLanguage || starting) {
      return;
    }
    setStarting(true);
    setError(null);
    try {
      const started = await startAudioTranscription(audioId, {
        language_code: selectedLanguage,
      });
      setJob(started);
      if (started.status === 'COMPLETED') {
        completedNotifiedRef.current = started.job_id;
        onTranscriptCompletedRef.current?.(started);
        void fetchExistingExtraction();
      }
    } catch (err) {
      setError(formatTranscriptionError(err));
    } finally {
      setStarting(false);
    }
  };

  const handleExtractRecipe = async () => {
    if (extracting || job?.status !== 'COMPLETED') {
      return;
    }
    setExtracting(true);
    setExtractionError(null);
    try {
      const result = await extractRecipeFromAudio(audioId);
      setExtraction(result);
      if (result.status === 'COMPLETED') {
        extractionNotifiedRef.current = result.extraction_id;
        onExtractionCompletedRef.current?.(result);
      } else if (result.error_message) {
        setExtractionError(result.error_message);
      }
    } catch (err) {
      setExtractionError(formatExtractionError(err));
    } finally {
      setExtracting(false);
    }
  };

  const isJobActive = job?.status === 'PENDING' || job?.status === 'IN_PROGRESS';
  const structuredRecipe = extraction?.structured_recipe ?? null;
  const uncertainIngredientCount = structuredRecipe
    ? structuredRecipe.ingredients.filter((item) => item.certainty !== 'EXPLICIT').length
    : 0;

  return (
    <div className="mt-4 rounded-xl border border-sand/45 bg-ivory/80 p-4 text-sm text-espresso">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-medium text-espresso">
          <FileText className="h-4 w-4 text-terracotta" />
          <span>Voice Transcription (Amazon Transcribe)</span>
        </div>
        {job ? (
          <span
            className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
              job.status === 'COMPLETED'
                ? 'border-sage/40 bg-sage/15 text-sage'
                : job.status === 'FAILED'
                  ? 'border-terracotta/40 bg-terracotta/15 text-terracotta'
                  : 'border-sand bg-sand/20 text-espresso'
            }`}
          >
            {job.status}
          </span>
        ) : null}
      </div>

      {initialLoading ? (
        <div className="mt-3 flex items-center gap-2 text-xs text-ink/70">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-terracotta" />
          <span>Checking transcription status…</span>
        </div>
      ) : null}

      {!initialLoading && (!job || job.status === 'FAILED') && canStartTranscription ? (
        <div className="mt-3 space-y-3">
          <div>
            <label
              htmlFor={`transcribe-lang-${audioId}`}
              className="mb-1 flex items-center gap-1.5 text-xs font-medium text-espresso"
            >
              <Languages className="h-3.5 w-3.5 text-terracotta" />
              Transcription Language (explicit AWS locale)
            </label>
            <select
              id={`transcribe-lang-${audioId}`}
              value={selectedLanguage}
              onChange={(event) =>
                setSelectedLanguage(event.target.value as TranscribeLanguageCode | '')
              }
              disabled={starting}
              className="w-full rounded-xl border border-sand/50 bg-paper px-3 py-2 text-xs text-espresso focus:border-terracotta focus:outline-none"
            >
              <option value="">Select Hindi (hi-IN) or English locale…</option>
              {TRANSCRIBE_LOCALE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            {defaultSpokenLanguage === 'Hinglish' && !selectedLanguage ? (
              <p className="mt-1 text-xs text-ink/65">
                Hinglish audio is preserved as spoken; choose the primary Amazon Transcribe
                locale (for example Hindi or English — India) before starting.
              </p>
            ) : null}
          </div>

          <Button
            variant="secondary"
            onClick={() => void handleStartTranscription()}
            disabled={!selectedLanguage || starting}
          >
            {starting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <FileText className="h-4 w-4" />
            )}
            {starting
              ? 'Starting Transcription…'
              : job?.status === 'FAILED'
                ? 'Retry Transcription'
                : 'Generate Transcript'}
          </Button>
        </div>
      ) : null}

      {isJobActive && job ? (
        <div
          role="status"
          className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-sand/40 bg-paper p-3 text-xs text-ink/80"
        >
          <div className="flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin text-terracotta" />
            <div>
              <p className="font-medium text-espresso">
                Transcription {job.status === 'PENDING' ? 'queued' : 'in progress'} (
                {job.language_code})
              </p>
              <p className="text-ink/65">
                Checking Amazon Transcribe automatically while preserving your original audio.
              </p>
            </div>
          </div>
          <Button
            variant="outline"
            onClick={() => void fetchCurrentStatus(true)}
            disabled={polling}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? 'animate-spin' : ''}`} />
            Check Status
          </Button>
        </div>
      ) : null}

      {job?.status === 'FAILED' ? (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-lg border border-terracotta/35 bg-terracotta/10 p-3 text-xs text-espresso"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
          <div>
            <p className="font-medium">Transcription job failed</p>
            <p className="mt-0.5 text-ink/80">
              {job.error_message || 'Amazon Transcribe could not complete this job.'}
            </p>
          </div>
        </div>
      ) : null}

      {error ? (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-lg border border-terracotta/35 bg-terracotta/10 p-3 text-xs text-espresso"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
          <div className="space-y-2">
            <p>{error}</p>
            {onManualEditRequested ? (
              <Button variant="outline" onClick={onManualEditRequested}>
                Enter &amp; Save Draft Manually Below
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}

      {job?.status === 'COMPLETED' && job.transcript_text !== null ? (
        <div className="mt-3 space-y-3">
          <div className="space-y-2 rounded-lg border border-sage/35 bg-paper p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-sage">
              <span className="inline-flex items-center gap-1.5 font-semibold">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Transcript ready ({job.detected_language || job.language_code})
              </span>
              {canStartTranscription ? (
                <span className="text-ink/60">Original audio preserved</span>
              ) : null}
            </div>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-espresso">
              {job.transcript_text || 'No speech detected in recording.'}
            </p>
          </div>

          {canStartTranscription && job.transcript_text.trim() ? (
            <div className="space-y-3 rounded-lg border border-sand/45 bg-paper p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-espresso">
                  <Sparkles className="h-3.5 w-3.5 text-terracotta" />
                  <span>Structured Recipe Draft (Amazon Bedrock)</span>
                </div>
                {extraction ? (
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase ${
                      extraction.status === 'COMPLETED'
                        ? 'border-sand bg-sand/20 text-espresso'
                        : extraction.status === 'FAILED'
                          ? 'border-terracotta/40 bg-terracotta/15 text-terracotta'
                          : 'border-sand/50 bg-ivory text-espresso'
                    }`}
                  >
                    {extraction.status === 'COMPLETED' ? 'DRAFT READY' : extraction.status}
                  </span>
                ) : null}
              </div>

              {(!extraction || extraction.status === 'FAILED') && !extracting ? (
                <div className="space-y-2">
                  <p className="text-xs leading-relaxed text-ink/75">
                    Structure ingredients and steps from this transcript while preserving spoken
                    expressions like &ldquo;thoda sa&rdquo; and &ldquo;andaaz se&rdquo;. Generated
                    recipes remain unpublished drafts until a family member reviews them.
                  </p>
                  <Button
                    variant="primary"
                    onClick={() => void handleExtractRecipe()}
                    disabled={extracting}
                  >
                    <Sparkles className="h-4 w-4" />
                    {extraction?.status === 'FAILED'
                      ? 'Retry Recipe Extraction'
                      : 'Generate Recipe from Transcript'}
                  </Button>
                </div>
              ) : null}

              {extracting ? (
                <div role="status" className="flex items-center gap-2 text-xs text-espresso">
                  <Loader2 className="h-4 w-4 animate-spin text-terracotta" />
                  <span>Extracting recipe draft from transcript via Amazon Bedrock…</span>
                </div>
              ) : null}

              {extractionError ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-lg border border-terracotta/35 bg-terracotta/10 p-3 text-xs text-espresso"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                  <div className="space-y-2">
                    <p>{extractionError}</p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="outline"
                        onClick={() => void handleExtractRecipe()}
                        disabled={extracting}
                      >
                        Retry Recipe Extraction
                      </Button>
                      {onManualEditRequested ? (
                        <Button variant="ghost" onClick={onManualEditRequested}>
                          Edit &amp; Save Draft Manually Below
                        </Button>
                      ) : null}
                    </div>
                  </div>
                </div>
              ) : null}

              {extraction?.status === 'COMPLETED' && structuredRecipe ? (
                <div className="space-y-3">
                  <div
                    role="note"
                    className="flex items-start gap-2 rounded-lg border border-sand bg-sand/20 p-3 text-xs text-espresso"
                  >
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                    <div>
                      <p className="font-semibold">
                        AI-Generated Draft — Requires Human Review Before Publishing
                      </p>
                      <p className="mt-0.5 text-ink/75">
                        Not yet a verified family recipe.{' '}
                        {uncertainIngredientCount > 0
                          ? `${uncertainIngredientCount} ingredient(s) are marked INFERRED or UNKNOWN and need family review.`
                          : 'Please verify extracted measurements and steps in the Recipe Editor before publishing.'}
                      </p>
                    </div>
                  </div>

                  <div className="space-y-2 text-xs">
                    <p className="font-serif text-base font-semibold text-espresso">
                      {structuredRecipe.title}
                    </p>
                    {structuredRecipe.description ? (
                      <p className="text-ink/80">{structuredRecipe.description}</p>
                    ) : null}
                    <div className="flex flex-wrap gap-2 text-[11px] text-ink/70">
                      <span>
                        Prep: {structuredRecipe.preparation_time ?? 'Not stated in transcript'}
                      </span>
                      <span>
                        Cook: {structuredRecipe.cooking_time ?? 'Not stated in transcript'}
                      </span>
                      <span>
                        Servings:{' '}
                        {structuredRecipe.servings !== null
                          ? structuredRecipe.servings
                          : 'Not stated in transcript'}
                      </span>
                    </div>
                  </div>

                  {structuredRecipe.ingredients.length > 0 ? (
                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold text-espresso">
                        Extracted Ingredients ({structuredRecipe.ingredients.length})
                      </p>
                      <ul className="space-y-1.5">
                        {structuredRecipe.ingredients.map((item, idx) => (
                          <li
                            key={`${item.name}-${idx}`}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sand/35 bg-ivory/60 px-2.5 py-2 text-xs"
                          >
                            <div>
                              <span className="font-medium text-espresso">{item.name}</span>{' '}
                              <span className="text-ink/75">
                                — {item.quantity ?? 'Not specified'}
                              </span>
                              <p className="text-[11px] italic text-ink/60">
                                Original phrase: &ldquo;{item.original_phrase}&rdquo;
                              </p>
                            </div>
                            <CertaintyBadge certainty={item.certainty} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {structuredRecipe.cooking_tips.length > 0 ? (
                    <div className="rounded-lg border border-sand/35 bg-ivory/50 p-2.5 text-xs">
                      <p className="font-semibold text-espresso">Extracted Cooking Tips</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink/75">
                        {structuredRecipe.cooking_tips.map((tip, idx) => (
                          <li key={idx}>{tip}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {extraction.recipe_id ? (
                    <div className="flex flex-wrap gap-2 pt-1">
                      <Link to={`/recipes/${extraction.recipe_id}/edit`}>
                        <Button variant="primary">
                          Review &amp; Edit Draft
                          <ArrowRight className="h-4 w-4" />
                        </Button>
                      </Link>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

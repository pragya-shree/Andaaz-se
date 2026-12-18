import { ChangeEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  Edit3,
  Loader2,
  Mic,
  Plus,
  RotateCcw,
  Save,
  Square,
  Trash2,
  Volume2,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { useApiHealth } from '@/hooks/useApiHealth';
import { useAudioRecorder } from '@/hooks/useAudioRecorder';
import { ApiError } from '@/services/api';
import {
  formatRecordingDuration,
  prepareAudioFileForUpload,
} from '@/services/audioHelpers';
import {
  extractRecipeDirectlyFromAudio,
  extractRecipeFromAudio,
  getAudioExtraction,
  getAudioTranscription,
  startAudioTranscription,
  uploadAndConfirmRecipeAudio,
} from '@/services/audioService';
import { withDevSession } from '@/services/devAuth';
import { listFamilies } from '@/services/familyService';
import {
  buildRecipeFormPayload,
  createInitialDraftFormState,
  formatIngredientQuantityForDisplay,
  isUnspecifiedQuantity,
  mapApiRecipeToDraftState,
  RecipeDraftFormState,
  renumberInstructions,
} from '@/services/recipeHelpers';
import { createRecipe, getRecipe, updateRecipe } from '@/services/recipeService';
import { ApiFamily, ApiRecipe, TranscribeLanguageCode } from '@/types/api';

type RecordingLanguage = 'Hindi' | 'Hinglish' | 'English';
type RecordFlowScreen = 'record' | 'consent' | 'preparing' | 'review' | 'saved';

const LANGUAGES: RecordingLanguage[] = ['Hindi', 'Hinglish', 'English'];

const POLL_INTERVAL_MS = 1500;
const MAX_POLL_ATTEMPTS = 40;

function resolveTranscribeLocale(language: RecordingLanguage): TranscribeLanguageCode {
  if (language === 'English') {
    return 'en-IN';
  }
  return 'hi-IN';
}

function describeSimpleProcessingFallback(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return 'Your sign-in session expired. Please sign in again so we can save your recipe.';
    }
    if (err.status === 413) {
      return 'This recording is too large to process automatically. Your recording is safe here, and you can add the recipe details yourself.';
    }
    if (err.status === 429) {
      return 'Too many requests just now, or the daily limit was reached. You can add the recipe details yourself below or try again later.';
    }
    if (err.status === 504 || err.status === 408) {
      return 'Preparing your recipe took too long just now. Your recording is safe here — you can try preparing again or add the recipe details yourself.';
    }
    if (err.status === 503) {
      return 'Automatic recipe writing is not available right now. Your recording is safe here, and you can add the recipe details yourself.';
    }
  }
  return 'We could not organize the recipe automatically right now. Your recording is safe here, and you can add the recipe details yourself.';
}

function waitMs(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

export function RecordRecipePage() {
  const { health } = useApiHealth();
  const isCloudStorageEnabled =
    health?.aws_mode === 's3-configured' || health?.aws_mode === 'cognito-and-s3-configured';
  const useGeminiDirectExtraction = Boolean(
    health?.ai_provider === 'gemini' ||
      (health?.ai_extraction_enabled && !isCloudStorageEnabled)
  );
  const canTryAutomaticExtraction = useGeminiDirectExtraction || isCloudStorageEnabled;

  const recorder = useAudioRecorder();

  const [screen, setScreen] = useState<RecordFlowScreen>('record');
  const [language, setLanguage] = useState<RecordingLanguage>('Hinglish');

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedFileUrl, setSelectedFileUrl] = useState<string | null>(null);
  const selectedFileUrlRef = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const audioPlayerRef = useRef<HTMLAudioElement | null>(null);
  const [showAudioPlayer, setShowAudioPlayer] = useState(false);

  const [activeFamily, setActiveFamily] = useState<ApiFamily | null>(null);
  const [familyLoading, setFamilyLoading] = useState(true);
  const [familyError, setFamilyError] = useState<string | null>(null);

  const [preparing, setPreparing] = useState(false);
  const [preparingFallbackMessage, setPreparingFallbackMessage] = useState<string | null>(null);
  const activePrepareRunRef = useRef(0);
  const mountedRef = useRef(true);

  // Review state
  const [draftForm, setDraftForm] = useState<RecipeDraftFormState>(() => ({
    ...createInitialDraftFormState('Hinglish'),
    ingredients: [],
    instructions: [],
  }));
  const [cookingTips, setCookingTips] = useState<string[]>([]);
  const [editingTitle, setEditingTitle] = useState(false);
  const [editingIngredientIndex, setEditingIngredientIndex] = useState<number | null>(null);
  const [editingStepIndex, setEditingStepIndex] = useState<number | null>(null);
  const [editingStory, setEditingStory] = useState(false);

  const [persistedRecipeId, setPersistedRecipeId] = useState<string | null>(null);
  const [savedRecipe, setSavedRecipe] = useState<ApiRecipe | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const saveInFlightRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      activePrepareRunRef.current += 1;
      if (selectedFileUrlRef.current) {
        URL.revokeObjectURL(selectedFileUrlRef.current);
        selectedFileUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let active = true;
    async function loadFamily() {
      setFamilyLoading(true);
      setFamilyError(null);
      try {
        const families = await withDevSession(() => listFamilies());
        if (!active) return;
        setActiveFamily(families[0] ?? null);
      } catch (err) {
        if (!active) return;
        setFamilyError(
          err instanceof Error
            ? err.message
            : 'We could not load your family cookbook right now.'
        );
      } finally {
        if (active) {
          setFamilyLoading(false);
        }
      }
    }
    void loadFamily();
    return () => {
      active = false;
    };
  }, []);

  const revokeSelectedFileUrl = () => {
    if (selectedFileUrlRef.current) {
      URL.revokeObjectURL(selectedFileUrlRef.current);
      selectedFileUrlRef.current = null;
    }
    setSelectedFileUrl(null);
  };

  const activeAudioFile = useMemo(
    () => selectedFile ?? recorder.recordedFile,
    [selectedFile, recorder.recordedFile]
  );
  const activePreviewUrl = selectedFile ? selectedFileUrl : recorder.previewUrl;
  const hasCompletedRecording =
    Boolean(activeAudioFile) &&
    recorder.status !== 'RECORDING' &&
    recorder.status !== 'PAUSED';

  const handleStartRecording = async () => {
    revokeSelectedFileUrl();
    setSelectedFile(null);
    setShowAudioPlayer(false);
    setPreparingFallbackMessage(null);
    setSaveError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    await recorder.startRecording();
  };

  const handleRecordAgain = () => {
    recorder.resetRecording();
    revokeSelectedFileUrl();
    setSelectedFile(null);
    setShowAudioPlayer(false);
    setPreparingFallbackMessage(null);
    setSaveError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleFileSelected = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    recorder.resetRecording();
    revokeSelectedFileUrl();
    setShowAudioPlayer(false);
    setPreparingFallbackMessage(null);
    setSaveError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    selectedFileUrlRef.current = objectUrl;
    setSelectedFileUrl(objectUrl);
    setSelectedFile(file);
  };

  const handleListenToRecording = () => {
    setShowAudioPlayer(true);
    const audioEl = audioPlayerRef.current;
    if (audioEl && typeof audioEl.play === 'function') {
      void Promise.resolve(audioEl.play()).catch(() => {
        // Browsers may restrict programmatic play in some environments; native controls remain visible.
      });
    }
  };

  const openReviewScreen = useCallback((forManualEntry: boolean) => {
    setSaveError(null);
    setEditingIngredientIndex(null);
    setEditingStepIndex(null);
    setEditingStory(false);
    setEditingTitle(forManualEntry);
    setScreen('review');
  }, []);

  const runAutomaticPreparation = useCallback(async () => {
    if (!activeAudioFile || !activeFamily) {
      return;
    }

    const runId = ++activePrepareRunRef.current;
    const isCurrentRun = () => mountedRef.current && activePrepareRunRef.current === runId;

    setPreparing(true);
    setPreparingFallbackMessage(null);

    if (!canTryAutomaticExtraction) {
      setPreparing(false);
      setPreparingFallbackMessage(
        'Automatic recipe writing is not turned on right now. Your recording is safe here, and you can add the recipe details yourself.'
      );
      return;
    }

    try {
      const uploadReady = prepareAudioFileForUpload(activeAudioFile);

      if (useGeminiDirectExtraction) {
        const directResult = await withDevSession(() =>
          extractRecipeDirectlyFromAudio({
            familyId: activeFamily.family_id,
            language,
            file: uploadReady,
          })
        );
        if (!isCurrentRun()) return;

        const structured = directResult.structured_recipe;
        setPersistedRecipeId(null);
        setDraftForm((prev) => ({
          ...prev,
          title: structured.title || '',
          originalLanguage: language,
          originalTranscript: directResult.original_transcript ?? '',
          familyStory: structured.family_story ?? '',
          ingredients: structured.ingredients.map((item) => ({
            name: item.name,
            quantity: isUnspecifiedQuantity(item.quantity) ? '' : item.quantity ?? '',
            originalPhrase: item.original_phrase,
            certainty: item.certainty,
          })),
          instructions: renumberInstructions(
            structured.instructions.map((step) => ({
              stepNumber: step.step_number,
              instruction: step.instruction,
            }))
          ),
        }));
        setCookingTips(structured.cooking_tips ?? []);
        setPreparing(false);
        openReviewScreen(false);
        return;
      }

      const confirmed = await uploadAndConfirmRecipeAudio({
        familyId: activeFamily.family_id,
        file: uploadReady,
      });
      if (!isCurrentRun()) return;

      let transcriptionJob = await startAudioTranscription(confirmed.audio_id, {
        language_code: resolveTranscribeLocale(language),
      });
      if (!isCurrentRun()) return;

      let pollCount = 0;
      while (
        (transcriptionJob.status === 'PENDING' || transcriptionJob.status === 'IN_PROGRESS') &&
        pollCount < MAX_POLL_ATTEMPTS
      ) {
        await waitMs(POLL_INTERVAL_MS);
        if (!isCurrentRun()) return;
        transcriptionJob = await getAudioTranscription(confirmed.audio_id);
        pollCount += 1;
      }

      if (!isCurrentRun()) return;
      if (transcriptionJob.status !== 'COMPLETED' || !transcriptionJob.transcript_text?.trim()) {
        throw new Error(
          transcriptionJob.error_message || 'Could not finish transcribing the recording.'
        );
      }

      const transcriptText = transcriptionJob.transcript_text.trim();
      setDraftForm((prev) => ({
        ...prev,
        originalLanguage: language,
        originalTranscript: transcriptText,
      }));

      let extractionJob = await extractRecipeFromAudio(confirmed.audio_id, {
        asyncJob: true,
      });
      if (!isCurrentRun()) return;

      let extractPollCount = 0;
      while (
        (extractionJob.status === 'PENDING' || extractionJob.status === 'IN_PROGRESS') &&
        extractPollCount < MAX_POLL_ATTEMPTS
      ) {
        await waitMs(POLL_INTERVAL_MS);
        if (!isCurrentRun()) return;
        extractionJob = await getAudioExtraction(confirmed.audio_id);
        extractPollCount += 1;
      }

      if (!isCurrentRun()) return;
      if (extractionJob.status !== 'COMPLETED' || !extractionJob.structured_recipe) {
        throw new Error(
          extractionJob.error_message || 'Could not organize the recipe automatically.'
        );
      }

      if (extractionJob.recipe_id) {
        setPersistedRecipeId(extractionJob.recipe_id);
        try {
          const fetchedRecipe = await withDevSession(() => getRecipe(extractionJob.recipe_id!));
          if (!isCurrentRun()) return;
          const mapped = mapApiRecipeToDraftState(fetchedRecipe);
          setDraftForm({
            ...mapped,
            originalLanguage: language,
          });
        } catch {
          const structured = extractionJob.structured_recipe;
          setDraftForm((prev) => ({
            ...prev,
            title: structured.title || '',
            originalLanguage: language,
            originalTranscript: transcriptText,
            familyStory: structured.family_story ?? '',
            ingredients: structured.ingredients.map((item) => ({
              name: item.name,
              quantity: isUnspecifiedQuantity(item.quantity) ? '' : item.quantity ?? '',
              originalPhrase: item.original_phrase,
              certainty: item.certainty,
            })),
            instructions: renumberInstructions(
              structured.instructions.map((step) => ({
                stepNumber: step.step_number,
                instruction: step.instruction,
              }))
            ),
          }));
        }
      } else {
        const structured = extractionJob.structured_recipe;
        setDraftForm((prev) => ({
          ...prev,
          title: structured.title || '',
          originalLanguage: language,
          originalTranscript: transcriptText,
          familyStory: structured.family_story ?? '',
          ingredients: structured.ingredients.map((item) => ({
            name: item.name,
            quantity: isUnspecifiedQuantity(item.quantity) ? '' : item.quantity ?? '',
            originalPhrase: item.original_phrase,
            certainty: item.certainty,
          })),
          instructions: renumberInstructions(
            structured.instructions.map((step) => ({
              stepNumber: step.step_number,
              instruction: step.instruction,
            }))
          ),
        }));
      }

      const tips = extractionJob.structured_recipe.cooking_tips ?? [];
      setCookingTips(tips);
      setPreparing(false);
      openReviewScreen(false);
    } catch (err) {
      if (!isCurrentRun()) return;
      setPreparing(false);
      setPreparingFallbackMessage(describeSimpleProcessingFallback(err));
    }
  }, [
    activeAudioFile,
    activeFamily,
    canTryAutomaticExtraction,
    language,
    openReviewScreen,
    useGeminiDirectExtraction,
  ]);

  const handleContinueFromRecording = () => {
    if (!hasCompletedRecording || !activeFamily) {
      return;
    }
    setDraftForm((prev) => ({
      ...prev,
      originalLanguage: language,
    }));
    if (useGeminiDirectExtraction) {
      setScreen('consent');
      return;
    }
    setScreen('preparing');
    void runAutomaticPreparation();
  };

  const handleConfirmAiConsent = () => {
    if (!hasCompletedRecording || !activeFamily) {
      return;
    }
    setScreen('preparing');
    void runAutomaticPreparation();
  };

  const handleCancelAiConsent = () => {
    setPreparing(false);
    setPreparingFallbackMessage(null);
    setScreen('record');
  };

  const handleBackFromPreparing = () => {
    activePrepareRunRef.current += 1;
    setPreparing(false);
    setPreparingFallbackMessage(null);
    setScreen('record');
  };

  const handleAddIngredient = () => {
    setSaveError(null);
    if (draftForm.title.trim()) {
      setEditingTitle(false);
    }
    setEditingStepIndex(null);
    setEditingStory(false);
    setDraftForm((prev) => {
      const nextIngredients = [
        ...prev.ingredients,
        {
          name: '',
          quantity: '',
          originalPhrase: '',
          certainty: 'UNKNOWN' as const,
        },
      ];
      setEditingIngredientIndex(nextIngredients.length - 1);
      return {
        ...prev,
        ingredients: nextIngredients,
      };
    });
  };

  const handleRemoveIngredient = (index: number) => {
    setSaveError(null);
    setDraftForm((prev) => ({
      ...prev,
      ingredients: prev.ingredients.filter((_, idx) => idx !== index),
    }));
    setEditingIngredientIndex((prev) => {
      if (prev === null) return null;
      if (prev === index) return null;
      return prev > index ? prev - 1 : prev;
    });
  };

  const handleAddStep = () => {
    setSaveError(null);
    if (draftForm.title.trim()) {
      setEditingTitle(false);
    }
    setEditingIngredientIndex(null);
    setEditingStory(false);
    setDraftForm((prev) => {
      const nextSteps = renumberInstructions([
        ...prev.instructions,
        { stepNumber: prev.instructions.length + 1, instruction: '' },
      ]);
      setEditingStepIndex(nextSteps.length - 1);
      return {
        ...prev,
        instructions: nextSteps,
      };
    });
  };

  const handleRemoveStep = (index: number) => {
    setSaveError(null);
    setDraftForm((prev) => ({
      ...prev,
      instructions: renumberInstructions(prev.instructions.filter((_, idx) => idx !== index)),
    }));
    setEditingStepIndex((prev) => {
      if (prev === null) return null;
      if (prev === index) return null;
      return prev > index ? prev - 1 : prev;
    });
  };

  const handleSaveRecipe = async () => {
    if (saveInFlightRef.current || !activeFamily) {
      return;
    }
    setSaveError(null);

    const tipsNote =
      cookingTips.length > 0 && !draftForm.familyStory.trim()
        ? cookingTips.join(' ')
        : draftForm.familyStory.trim();

    let payload: ReturnType<typeof buildRecipeFormPayload>;
    try {
      payload = buildRecipeFormPayload({
        ...draftForm,
        originalLanguage: language,
        familyStory: tipsNote,
      });
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : 'Please give your recipe a name before saving.'
      );
      setEditingTitle(true);
      return;
    }

    saveInFlightRef.current = true;
    setSaving(true);
    try {
      let persisted: ApiRecipe;
      if (persistedRecipeId) {
        const { original_transcript: _ignored, ...updatePayload } = payload;
        persisted = await withDevSession(() => updateRecipe(persistedRecipeId, updatePayload));
      } else {
        persisted = await withDevSession(() =>
          createRecipe({
            family_id: activeFamily.family_id,
            ...payload,
          })
        );
      }

      setPersistedRecipeId(persisted.recipe_id);
      setSavedRecipe(persisted);
      setDraftForm(mapApiRecipeToDraftState(persisted));
      setScreen('saved');
    } catch (err) {
      setSaveError(
        err instanceof Error
          ? err.message
          : 'We could not save your recipe right now. Please try again.'
      );
    } finally {
      saveInFlightRef.current = false;
      setSaving(false);
    }
  };

  const handleResetAll = () => {
    activePrepareRunRef.current += 1;
    recorder.resetRecording();
    revokeSelectedFileUrl();
    setSelectedFile(null);
    setShowAudioPlayer(false);
    setPreparing(false);
    setPreparingFallbackMessage(null);
    setDraftForm({
      ...createInitialDraftFormState(language),
      ingredients: [],
      instructions: [],
    });
    setCookingTips([]);
    setPersistedRecipeId(null);
    setSavedRecipe(null);
    setSaveError(null);
    setEditingTitle(false);
    setEditingIngredientIndex(null);
    setEditingStepIndex(null);
    setEditingStory(false);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    setScreen('record');
  };

  if (familyLoading) {
    return (
      <div className="mx-auto max-w-2xl py-12">
        <Card className="flex items-center justify-center gap-3 py-12 text-lg text-espresso">
          <Loader2 className="h-6 w-6 animate-spin text-terracotta" />
          <span>Opening your family cookbook...</span>
        </Card>
      </div>
    );
  }

  if (familyError || !activeFamily) {
    return (
      <div className="mx-auto max-w-2xl py-8">
        <Card className="space-y-4 p-8 text-center">
          <h1 className="font-serif text-3xl font-semibold text-espresso">
            {familyError ? 'Could not open your cookbook' : 'Join a family circle first'}
          </h1>
          <p className="text-base leading-relaxed text-ink/80">
            {familyError ??
              'Recipes are saved inside a family circle. Join or create your family circle to begin.'}
          </p>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <Link to="/family">
              <Button variant="primary" className="px-6 py-3 text-base">
                Go to Family Circle
              </Button>
            </Link>
            <Link to="/cookbook">
              <Button variant="outline" className="px-6 py-3 text-base">
                Back to Cookbook
              </Button>
            </Link>
          </div>
        </Card>
      </div>
    );
  }

  const showStorySection = Boolean(draftForm.familyStory.trim() || cookingTips.length > 0);
  const displayedStoryText =
    draftForm.familyStory.trim() || (cookingTips.length > 0 ? cookingTips.join(' ') : '');

  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-8">
      {/* Screen 1 — Record Recipe */}
      {screen === 'record' ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link
              to="/add-recipe"
              className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso hover:text-terracotta"
            >
              <ArrowLeft className="h-5 w-5" />
              Back to Recipe Options
            </Link>
          </div>

          <Card className="space-y-8 p-6 sm:p-10">
            <div className="space-y-2 text-center">
              <h1 className="font-serif text-3xl font-semibold text-espresso sm:text-4xl">
                Let&apos;s save a family recipe
              </h1>
              <p className="text-base text-ink/80 sm:text-lg">
                Tell us how you make it. Take your time.
              </p>
            </div>

            {/* Three language choices */}
            <div className="space-y-2">
              <p className="text-center text-sm font-medium text-espresso/80">
                Choose the language you will speak in
              </p>
              <div className="grid grid-cols-3 gap-3" role="group" aria-label="Language choice">
                {LANGUAGES.map((lang) => {
                  const selected = language === lang;
                  return (
                    <button
                      key={lang}
                      type="button"
                      aria-pressed={selected}
                      disabled={recorder.status === 'RECORDING'}
                      onClick={() => setLanguage(lang)}
                      className={`min-h-14 rounded-2xl border px-3 py-3 text-base font-semibold transition-colors disabled:opacity-60 sm:text-lg ${
                        selected
                          ? 'border-terracotta bg-terracotta text-paper shadow-sm'
                          : 'border-sand/70 bg-ivory text-espresso hover:bg-ivory-dark'
                      }`}
                    >
                      {lang}
                    </button>
                  );
                })}
              </div>
            </div>

            {recorder.error ? (
              <div
                role="alert"
                className="flex items-start gap-3 rounded-2xl border border-terracotta/40 bg-terracotta/10 p-4 text-base text-espresso"
              >
                <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
                <p>{recorder.error}</p>
              </div>
            ) : null}

            {/* Main recording action area */}
            <div className="flex flex-col items-center space-y-6 rounded-3xl border border-sand/45 bg-ivory/80 px-5 py-8 text-center">
              {recorder.status === 'RECORDING' ? (
                <>
                  <div className="inline-flex items-center gap-2.5 rounded-full bg-terracotta/15 px-4 py-2 text-base font-semibold text-terracotta">
                    <span
                      aria-hidden="true"
                      className="h-3 w-3 animate-pulse rounded-full bg-terracotta"
                    />
                    Recording...
                  </div>
                  <p
                    className="font-mono text-4xl font-semibold tracking-wider text-espresso sm:text-5xl"
                    aria-live="polite"
                  >
                    {formatRecordingDuration(recorder.durationSeconds)}
                  </p>
                  <Button
                    variant="secondary"
                    onClick={recorder.stopRecording}
                    className="min-h-16 w-full max-w-sm rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
                  >
                    <Square className="h-5 w-5" />
                    Stop Recording
                  </Button>
                </>
              ) : hasCompletedRecording ? (
                <>
                  <div className="inline-flex items-center gap-2 rounded-full bg-sage-light px-4 py-1.5 text-base font-medium text-sage">
                    <CheckCircle2 className="h-5 w-5" />
                    Recording ready
                    {recorder.durationSeconds > 0
                      ? ` (${formatRecordingDuration(recorder.durationSeconds)})`
                      : ''}
                  </div>

                  {activePreviewUrl ? (
                    <div className="w-full max-w-md space-y-3">
                      <Button
                        variant="outline"
                        onClick={handleListenToRecording}
                        className="min-h-14 w-full rounded-2xl px-6 py-3 text-base font-semibold"
                      >
                        <Volume2 className="h-5 w-5 text-terracotta" />
                        Listen to Recording
                      </Button>

                      <audio
                        ref={audioPlayerRef}
                        controls
                        src={activePreviewUrl}
                        aria-label="Recorded recipe audio"
                        className={`w-full ${showAudioPlayer ? 'block' : 'block'}`}
                      >
                        Your browser does not support audio playback.
                      </audio>
                    </div>
                  ) : null}

                  <div className="flex w-full max-w-md flex-col gap-3 pt-1">
                    <Button
                      variant="primary"
                      onClick={handleContinueFromRecording}
                      className="min-h-16 w-full rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
                    >
                      Continue
                      <ArrowRight className="h-5 w-5" />
                    </Button>

                    <Button
                      variant="ghost"
                      onClick={handleRecordAgain}
                      className="min-h-12 w-full rounded-2xl text-base text-espresso"
                    >
                      <RotateCcw className="h-4 w-4" />
                      Record Again
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  {recorder.isSupported ? (
                    <Button
                      variant="primary"
                      onClick={() => void handleStartRecording()}
                      className="min-h-16 w-full max-w-sm rounded-2xl px-8 py-5 text-lg font-semibold sm:text-xl"
                    >
                      <Mic className="h-6 w-6" />
                      Start Recording
                    </Button>
                  ) : (
                    <div className="space-y-3">
                      <p className="text-base text-espresso">
                        Live microphone recording is not available on this device.
                      </p>
                      <label
                        htmlFor="recipe-audio-upload"
                        className="inline-flex min-h-14 cursor-pointer items-center justify-center gap-2 rounded-2xl bg-terracotta px-7 py-3.5 text-base font-semibold text-paper shadow-sm hover:bg-terracotta-dark"
                      >
                        Choose an Audio Recording
                      </label>
                    </div>
                  )}

                  {/* Unobtrusive fallback for choosing a pre-recorded audio file */}
                  <div className="pt-1">
                    <label
                      htmlFor="recipe-audio-upload"
                      className="cursor-pointer text-sm font-medium text-espresso/75 underline decoration-sand underline-offset-4 hover:text-terracotta"
                    >
                      Or choose a saved audio recording
                      <input
                        ref={fileInputRef}
                        id="recipe-audio-upload"
                        type="file"
                        accept="audio/*"
                        onChange={handleFileSelected}
                        className="sr-only"
                      />
                    </label>
                  </div>
                </>
              )}
            </div>
          </Card>
        </>
      ) : null}

      {/* Screen 1b — Google AI Consent Notice before uploading audio to Gemini */}
      {screen === 'consent' ? (
        <>
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={handleCancelAiConsent}
              className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso hover:text-terracotta"
            >
              <ArrowLeft className="h-5 w-5" />
              Back
            </button>
          </div>

          <Card className="space-y-6 p-6 sm:p-10">
            <div className="space-y-3 text-center">
              <h1 className="font-serif text-3xl font-semibold text-espresso">
                Ready to prepare your recipe?
              </h1>
              <p className="mx-auto max-w-xl text-base leading-relaxed text-ink/85 sm:text-lg">
                With your permission, your voice recording will be sent to Google&apos;s AI service
                to write down your ingredients and cooking steps. You can review and change
                everything before saving, or cancel and enter the recipe yourself.
              </p>
            </div>

            {activePreviewUrl ? (
              <div className="mx-auto max-w-md space-y-2 rounded-2xl border border-sand/50 bg-ivory/75 p-4">
                <p className="flex items-center gap-2 text-sm font-semibold text-espresso">
                  <Volume2 className="h-4 w-4 text-terracotta" />
                  Listen to Recording
                </p>
                <audio
                  controls
                  src={activePreviewUrl}
                  aria-label="Recorded recipe audio"
                  className="w-full"
                >
                  Your browser does not support audio playback.
                </audio>
              </div>
            ) : null}

            <div className="mx-auto flex w-full max-w-md flex-col gap-3 pt-2">
              <Button
                variant="primary"
                onClick={handleConfirmAiConsent}
                className="min-h-16 w-full rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
              >
                Yes, Prepare My Recipe
                <ArrowRight className="h-5 w-5" />
              </Button>

              <Button
                variant="outline"
                onClick={() => openReviewScreen(true)}
                className="min-h-14 w-full rounded-2xl px-6 py-3 text-base font-semibold"
              >
                Add Recipe Details Yourself
              </Button>

              <Button
                variant="ghost"
                onClick={handleCancelAiConsent}
                className="min-h-12 w-full rounded-2xl text-base text-espresso"
              >
                Cancel
              </Button>
            </div>
          </Card>
        </>
      ) : null}

      {/* Screen 2 — Preparing the Recipe */}
      {screen === 'preparing' ? (
        <>
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={handleBackFromPreparing}
              className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso hover:text-terracotta"
            >
              <ArrowLeft className="h-5 w-5" />
              Back
            </button>
          </div>

          <Card className="space-y-6 p-8 text-center sm:p-12">
            {preparing ? (
              <div role="status" className="space-y-4 py-6">
                <Loader2 className="mx-auto h-12 w-12 animate-spin text-terracotta" />
                <h1 className="font-serif text-3xl font-semibold text-espresso">
                  Preparing your recipe...
                </h1>
                <p className="text-base text-ink/75">
                  Please wait a moment while we listen and write down your steps.
                </p>
              </div>
            ) : (
              <div className="space-y-5">
                <h1 className="font-serif text-3xl font-semibold text-espresso">
                  Your recording is ready
                </h1>
                <p className="mx-auto max-w-lg text-base leading-relaxed text-ink/80">
                  {preparingFallbackMessage}
                </p>

                {activePreviewUrl ? (
                  <div className="mx-auto max-w-md space-y-2 rounded-2xl border border-sand/50 bg-ivory/75 p-4 text-left">
                    <p className="flex items-center gap-2 text-sm font-semibold text-espresso">
                      <Volume2 className="h-4 w-4 text-terracotta" />
                      Listen to Recording
                    </p>
                    <audio
                      controls
                      src={activePreviewUrl}
                      aria-label="Recorded recipe audio"
                      className="w-full"
                    >
                      Your browser does not support audio playback.
                    </audio>
                  </div>
                ) : null}

                <div className="flex flex-col items-center gap-5 pt-2">
                  <Button
                    variant="primary"
                    onClick={() => openReviewScreen(true)}
                    className="min-h-16 w-full max-w-sm rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
                  >
                    Add Recipe Details
                    <ArrowRight className="h-5 w-5" />
                  </Button>

                  {canTryAutomaticExtraction ? (
                    <Button
                      variant="outline"
                      onClick={() => void runAutomaticPreparation()}
                      className="min-h-12 w-full max-w-sm rounded-2xl text-base"
                    >
                      Try Preparing Again
                    </Button>
                  ) : null}

                  <div className="space-y-1.5 pt-2 text-center">
                    <Link
                      to="/editor"
                      className="inline-block text-base font-semibold text-espresso underline decoration-terracotta/60 underline-offset-4 transition-colors hover:text-terracotta sm:text-lg"
                    >
                      Skip Recording &amp; Write Recipe
                    </Link>
                    <p className="text-base text-ink/75">
                      Start a recipe without using a voice recording.
                    </p>
                  </div>
                </div>
              </div>
            )}
          </Card>
        </>
      ) : null}

      {/* Screen 3 — Review Your Recipe */}
      {screen === 'review' ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => {
                setSaveError(null);
                setScreen('record');
              }}
              className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso hover:text-terracotta"
            >
              <ArrowLeft className="h-5 w-5" />
              Back
            </button>
          </div>

          {activePreviewUrl ? (
            <Card className="flex flex-col gap-3 border-sand/50 bg-paper p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-espresso">
                <Volume2 className="h-4 w-4 shrink-0 text-terracotta" />
                <span>Listen to Recording</span>
              </div>
              <audio
                controls
                src={activePreviewUrl}
                aria-label="Recorded recipe audio"
                className="w-full sm:max-w-md"
              >
                Your browser does not support audio playback.
              </audio>
            </Card>
          ) : null}

          {saveError ? (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-2xl border border-terracotta/45 bg-terracotta/10 p-4 text-base text-espresso"
            >
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
              <p>{saveError}</p>
            </div>
          ) : null}

          <Card className="space-y-8 p-6 sm:p-10">
            {/* Recipe Name */}
            <section className="border-b border-sand/40 pb-6">
              {editingTitle || !draftForm.title.trim() ? (
                <div className="space-y-3">
                  <label
                    htmlFor="review-recipe-name"
                    className="block text-base font-semibold text-espresso"
                  >
                    Recipe name
                  </label>
                  <div className="flex flex-col gap-3 sm:flex-row">
                    <input
                      id="review-recipe-name"
                      type="text"
                      value={draftForm.title}
                      onChange={(e) => {
                        setSaveError(null);
                        setDraftForm((prev) => ({ ...prev, title: e.target.value }));
                      }}
                      placeholder="For example: Dadi's Kali Dal"
                      className="min-h-14 flex-1 rounded-2xl border border-sand bg-ivory px-4 py-3 font-serif text-2xl text-espresso focus:border-terracotta focus:outline-none"
                    />
                    {draftForm.title.trim() ? (
                      <Button
                        variant="outline"
                        onClick={() => setEditingTitle(false)}
                        className="min-h-14 rounded-2xl px-5 text-base"
                      >
                        <Check className="h-4 w-4" />
                        Done
                      </Button>
                    ) : null}
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => setEditingTitle(true)}
                    className="text-left font-serif text-3xl font-semibold text-espresso hover:text-terracotta sm:text-4xl"
                  >
                    {draftForm.title}
                  </button>
                  <Button
                    variant="outline"
                    onClick={() => setEditingTitle(true)}
                    className="rounded-xl px-4 py-2 text-sm"
                  >
                    <Edit3 className="h-4 w-4" />
                    Edit Name
                  </Button>
                </div>
              )}
            </section>

            {/* Ingredients */}
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="font-serif text-2xl font-semibold text-espresso">Ingredients</h2>
                <Button
                  variant="outline"
                  onClick={handleAddIngredient}
                  className="min-h-11 rounded-xl px-4 py-2 text-base"
                >
                  <Plus className="h-4 w-4" />
                  Add Ingredient
                </Button>
              </div>

              {draftForm.ingredients.length === 0 ? (
                <p className="rounded-2xl bg-ivory/80 p-4 text-base text-ink/75">
                  No ingredients listed yet. Tap &ldquo;Add Ingredient&rdquo; to add one.
                </p>
              ) : (
                <ul className="space-y-3">
                  {draftForm.ingredients.map((item, idx) => {
                    const isEditing = editingIngredientIndex === idx;
                    const displayQty = formatIngredientQuantityForDisplay(item.quantity);
                    return (
                      <li
                        key={idx}
                        className="rounded-2xl border border-sand/50 bg-ivory/75 p-4"
                      >
                        {isEditing ? (
                          <div className="space-y-3">
                            <div className="grid gap-3 sm:grid-cols-2">
                              <div>
                                <label
                                  htmlFor={`review-ing-name-${idx}`}
                                  className="block text-sm font-medium text-espresso"
                                >
                                  Ingredient
                                </label>
                                <input
                                  id={`review-ing-name-${idx}`}
                                  type="text"
                                  value={item.name}
                                  onChange={(e) => {
                                    const next = e.target.value;
                                    setDraftForm((prev) => ({
                                      ...prev,
                                      ingredients: prev.ingredients.map((ing, i) =>
                                        i === idx ? { ...ing, name: next } : ing
                                      ),
                                    }));
                                  }}
                                  placeholder="For example: Haldi"
                                  className="mt-1 min-h-12 w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                                />
                              </div>
                              <div>
                                <label
                                  htmlFor={`review-ing-qty-${idx}`}
                                  className="block text-sm font-medium text-espresso"
                                >
                                  Amount (optional)
                                </label>
                                <input
                                  id={`review-ing-qty-${idx}`}
                                  type="text"
                                  value={item.quantity}
                                  onChange={(e) => {
                                    const next = e.target.value;
                                    setDraftForm((prev) => ({
                                      ...prev,
                                      ingredients: prev.ingredients.map((ing, i) =>
                                        i === idx ? { ...ing, quantity: next } : ing
                                      ),
                                    }));
                                  }}
                                  placeholder="Optional (e.g., thoda sa)"
                                  className="mt-1 min-h-12 w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                                />
                              </div>
                            </div>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <Button
                                variant="ghost"
                                onClick={() => handleRemoveIngredient(idx)}
                                className="text-sm text-terracotta hover:bg-terracotta/10"
                              >
                                <Trash2 className="h-4 w-4" />
                                Remove Ingredient
                              </Button>
                              <Button
                                variant="outline"
                                onClick={() => setEditingIngredientIndex(null)}
                                className="text-sm"
                              >
                                <Check className="h-4 w-4" />
                                Done
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="flex items-center justify-between gap-3">
                            <button
                              type="button"
                              onClick={() => setEditingIngredientIndex(idx)}
                              className="flex-1 text-left text-lg text-espresso hover:text-terracotta"
                            >
                              <span className="font-medium">
                                {item.name.trim() || 'Tap to name ingredient'}
                              </span>
                              {displayQty ? (
                                <span className="text-ink/80"> — {displayQty}</span>
                              ) : null}
                            </button>
                            <div className="flex items-center gap-2">
                              <Button
                                variant="outline"
                                onClick={() => setEditingIngredientIndex(idx)}
                                className="px-3 py-1.5 text-sm"
                              >
                                Edit
                              </Button>
                              <Button
                                variant="ghost"
                                onClick={() => handleRemoveIngredient(idx)}
                                className="px-3 py-1.5 text-sm text-terracotta hover:bg-terracotta/10"
                              >
                                Remove
                              </Button>
                            </div>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            {/* Cooking Instructions */}
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="font-serif text-2xl font-semibold text-espresso">
                  Cooking Instructions
                </h2>
                <Button
                  variant="outline"
                  onClick={handleAddStep}
                  className="min-h-11 rounded-xl px-4 py-2 text-base"
                >
                  <Plus className="h-4 w-4" />
                  Add Step
                </Button>
              </div>

              {draftForm.instructions.length === 0 ? (
                <p className="rounded-2xl bg-ivory/80 p-4 text-base text-ink/75">
                  No cooking steps added yet. Tap &ldquo;Add Step&rdquo; to add one.
                </p>
              ) : (
                <ol className="space-y-3">
                  {draftForm.instructions.map((step, idx) => {
                    const isEditing = editingStepIndex === idx;
                    return (
                      <li
                        key={step.stepNumber}
                        className="rounded-2xl border border-sand/50 bg-ivory/75 p-4"
                      >
                        {isEditing ? (
                          <div className="space-y-3">
                            <label
                              htmlFor={`review-step-${idx}`}
                              className="block text-sm font-medium text-espresso"
                            >
                              Step {step.stepNumber}
                            </label>
                            <textarea
                              id={`review-step-${idx}`}
                              rows={3}
                              value={step.instruction}
                              onChange={(e) => {
                                const next = e.target.value;
                                setDraftForm((prev) => ({
                                  ...prev,
                                  instructions: prev.instructions.map((s, i) =>
                                    i === idx ? { ...s, instruction: next } : s
                                  ),
                                }));
                              }}
                              placeholder="Describe this cooking step..."
                              className="w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                            />
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <Button
                                variant="ghost"
                                onClick={() => handleRemoveStep(idx)}
                                className="text-sm text-terracotta hover:bg-terracotta/10"
                              >
                                <Trash2 className="h-4 w-4" />
                                Remove Step
                              </Button>
                              <Button
                                variant="outline"
                                onClick={() => setEditingStepIndex(null)}
                                className="text-sm"
                              >
                                <Check className="h-4 w-4" />
                                Done
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="flex items-start justify-between gap-3">
                            <button
                              type="button"
                              onClick={() => setEditingStepIndex(idx)}
                              className="flex flex-1 items-start gap-3 text-left text-lg leading-relaxed text-espresso hover:text-terracotta"
                            >
                              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-sand bg-paper font-serif text-base font-semibold text-espresso">
                                {step.stepNumber}
                              </span>
                              <span>
                                {step.instruction.trim() || 'Tap to write this cooking step'}
                              </span>
                            </button>
                            <div className="flex shrink-0 items-center gap-2">
                              <Button
                                variant="outline"
                                onClick={() => setEditingStepIndex(idx)}
                                className="px-3 py-1.5 text-sm"
                              >
                                Edit
                              </Button>
                              <Button
                                variant="ghost"
                                onClick={() => handleRemoveStep(idx)}
                                className="px-3 py-1.5 text-sm text-terracotta hover:bg-terracotta/10"
                              >
                                Remove
                              </Button>
                            </div>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>

            {/* Dadi's special tips or story — shown when present or when adding an optional story */}
            {showStorySection || editingStory ? (
              <section className="space-y-3 border-t border-sand/40 pt-6">
                <div className="flex items-center justify-between gap-3">
                  <h2 className="font-serif text-2xl font-semibold text-espresso">
                    Dadi&apos;s Special Tips &amp; Story
                  </h2>
                  {!editingStory ? (
                    <Button
                      variant="outline"
                      onClick={() => {
                        if (!draftForm.familyStory.trim() && cookingTips.length > 0) {
                          setDraftForm((prev) => ({
                            ...prev,
                            familyStory: cookingTips.join(' '),
                          }));
                        }
                        setEditingStory(true);
                      }}
                      className="px-3 py-1.5 text-sm"
                    >
                      Edit
                    </Button>
                  ) : null}
                </div>

                {editingStory ? (
                  <div className="space-y-3">
                    <label
                      htmlFor="review-family-story"
                      className="block text-sm font-medium text-espresso"
                    >
                      Family story or tip (optional)
                    </label>
                    <textarea
                      id="review-family-story"
                      rows={3}
                      value={draftForm.familyStory}
                      onChange={(e) =>
                        setDraftForm((prev) => ({ ...prev, familyStory: e.target.value }))
                      }
                      placeholder="When does your family enjoy this dish, or any special tip?"
                      className="w-full rounded-xl border border-sand bg-ivory px-4 py-3 text-base text-ink focus:border-terracotta focus:outline-none"
                    />
                    <Button
                      variant="outline"
                      onClick={() => setEditingStory(false)}
                      className="text-sm"
                    >
                      <Check className="h-4 w-4" />
                      Done
                    </Button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      if (!draftForm.familyStory.trim() && cookingTips.length > 0) {
                        setDraftForm((prev) => ({
                          ...prev,
                          familyStory: cookingTips.join(' '),
                        }));
                      }
                      setEditingStory(true);
                    }}
                    className="block w-full rounded-2xl border border-sand/50 bg-ivory/75 p-4 text-left font-serif text-lg italic leading-relaxed text-espresso hover:border-terracotta/50"
                  >
                    &ldquo;{displayedStoryText}&rdquo;
                  </button>
                )}
              </section>
            ) : (
              <div className="border-t border-sand/40 pt-5">
                <Button
                  variant="outline"
                  onClick={() => setEditingStory(true)}
                  className="min-h-11 rounded-xl px-4 py-2 text-base"
                >
                  <Plus className="h-4 w-4" />
                  Add Family Story (Optional)
                </Button>
              </div>
            )}

            {/* Prominent single Save Recipe button */}
            <div className="border-t border-sand/40 pt-6">
              <Button
                variant="primary"
                disabled={saving}
                onClick={() => void handleSaveRecipe()}
                className="min-h-16 w-full rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
              >
                {saving ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : (
                  <Save className="h-5 w-5" />
                )}
                {saving ? 'Saving Recipe...' : 'Save Recipe'}
              </Button>
            </div>
          </Card>
        </>
      ) : null}

      {/* Screen 4 — Saved Confirmation */}
      {screen === 'saved' && savedRecipe ? (
        <Card className="space-y-6 p-8 text-center sm:p-12" role="status">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-sage-light text-sage">
            <CheckCircle2 className="h-9 w-9" />
          </div>
          <div className="space-y-2">
            <h1 className="font-serif text-3xl font-semibold text-espresso">
              Your recipe has been saved to the family cookbook!
            </h1>
            <p className="text-lg text-ink/80">&ldquo;{savedRecipe.title}&rdquo;</p>
          </div>

          <div className="flex flex-col items-center gap-3 pt-2">
            <Link to="/cookbook" className="w-full max-w-sm">
              <Button variant="primary" className="min-h-14 w-full rounded-2xl text-lg font-semibold">
                <BookOpen className="h-5 w-5" />
                View Family Cookbook
              </Button>
            </Link>
            <Link to={`/recipes/${savedRecipe.recipe_id}`} className="w-full max-w-sm">
              <Button variant="outline" className="min-h-12 w-full rounded-2xl text-base">
                See Saved Recipe
              </Button>
            </Link>
            <Button
              variant="ghost"
              onClick={handleResetAll}
              className="min-h-12 w-full max-w-sm rounded-2xl text-base"
            >
              Save Another Recipe
            </Button>
          </div>
        </Card>
      ) : null}
    </div>
  );
}

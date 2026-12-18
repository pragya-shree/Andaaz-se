import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Eye,
  Info,
  Loader2,
  Mic,
  Plus,
  RotateCcw,
  Save,
  Send,
  ShieldAlert,
  Square,
  Trash2,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { RecipeDraftFormFields } from '@/components/RecipeDraftFormFields';
import { RecipeNotFound } from '@/components/RecipeNotFound';
import { useApiHealth } from '@/hooks/useApiHealth';
import { useAudioRecorder } from '@/hooks/useAudioRecorder';
import { ApiError } from '@/services/api';
import {
  extractAudioIdFromReference,
  formatRecordingDuration,
  prepareAudioFileForUpload,
} from '@/services/audioHelpers';
import {
  getAudioExtraction,
  getAudioTranscription,
  startAudioTranscription,
  uploadAndConfirmRecipeAudio,
} from '@/services/audioService';
import { withDevSession } from '@/services/devAuth';
import { getMyMembership, listFamilies } from '@/services/familyService';
import {
  buildRecipeFormPayload,
  createEmptyIngredient,
  createInitialDraftFormState,
  mapApiRecipeToDraftState,
  RecipeDraftFormState,
  renumberInstructions,
} from '@/services/recipeHelpers';
import {
  createRecipe,
  deleteRecipe,
  getRecipe,
  transitionRecipeStatus,
  updateRecipe,
} from '@/services/recipeService';
import {
  ApiFamily,
  ApiFamilyMembership,
  ApiRecipe,
  ApiUser,
  RecipeExtractionJobResponse,
} from '@/types/api';
import { RecipeStatus } from '@/types';

export function RecipeEditorPage() {
  const { recipeId } = useParams<{ recipeId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const isCreateMode = !recipeId;
  const { health } = useApiHealth();
  const isCloudStorageEnabled =
    health?.aws_mode === 's3-configured' || health?.aws_mode === 'cognito-and-s3-configured';
  const tipRecorder = useAudioRecorder();

  const [currentUser, setCurrentUser] = useState<ApiUser | null>(null);
  const [families, setFamilies] = useState<ApiFamily[]>([]);
  const [selectedFamilyId, setSelectedFamilyId] = useState('');
  const [existingRecipe, setExistingRecipe] = useState<ApiRecipe | null>(null);
  const [membership, setMembership] = useState<ApiFamilyMembership | null>(null);

  const [form, setForm] = useState<RecipeDraftFormState>(() =>
    createInitialDraftFormState('Hinglish')
  );

  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const saveInFlightRef = useRef(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [aiExtraction, setAiExtraction] = useState<RecipeExtractionJobResponse | null>(null);
  const [aiReviewConfirmed, setAiReviewConfirmed] = useState(false);
  const [createdRecipe, setCreatedRecipe] = useState<ApiRecipe | null>(null);
  const [tipSelectedFile, setTipSelectedFile] = useState<File | null>(null);
  const [tipSelectedFileUrl, setTipSelectedFileUrl] = useState<string | null>(null);
  const tipSelectedFileUrlRef = useRef<string | null>(null);
  const tipFileInputRef = useRef<HTMLInputElement | null>(null);
  const tipAudioPlayerRef = useRef<HTMLAudioElement | null>(null);
  const [voiceSaveStatus, setVoiceSaveStatus] = useState<{
    kind: 'none' | 'cloud' | 'local-only';
    message?: string;
  }>({ kind: 'none' });
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const revokeTipFileUrl = useCallback(() => {
    if (tipSelectedFileUrlRef.current) {
      URL.revokeObjectURL(tipSelectedFileUrlRef.current);
      tipSelectedFileUrlRef.current = null;
    }
    setTipSelectedFileUrl(null);
  }, []);

  useEffect(() => {
    return () => {
      revokeTipFileUrl();
    };
  }, [revokeTipFileUrl]);

  const activeVoiceTipFile = tipSelectedFile ?? tipRecorder.recordedFile;
  const activeVoiceTipUrl = tipSelectedFile ? tipSelectedFileUrl : tipRecorder.previewUrl;
  const hasCompletedVoiceTip =
    Boolean(activeVoiceTipFile) &&
    tipRecorder.status !== 'RECORDING' &&
    tipRecorder.status !== 'PAUSED';

  const applyRecipeToForm = useCallback((recipe: ApiRecipe) => {
    setExistingRecipe(recipe);
    setSelectedFamilyId(recipe.family_id);
    setForm(mapApiRecipeToDraftState(recipe));
  }, []);

  const loadEditor = useCallback(async () => {
    setLoading(true);
    setNotFound(false);
    setLoadError(null);
    const routeFeedback = (location.state as { feedbackMessage?: string } | null)?.feedbackMessage;
    setFeedback(routeFeedback ? { type: 'success', message: routeFeedback } : null);
    setConfirmingDelete(false);

    try {
      await withDevSession(async (session) => {
        setCurrentUser(session.user);
        const userFamilies = await listFamilies();
        setFamilies(userFamilies);

        if (!recipeId) {
          setExistingRecipe(null);
          setCreatedRecipe(null);
          setVoiceSaveStatus({ kind: 'none' });
          setTipSelectedFile(null);
          revokeTipFileUrl();
          setMembership(null);
          setAiExtraction(null);
          setAiReviewConfirmed(false);
          setSelectedFamilyId(userFamilies[0]?.family_id ?? '');
          setForm(createInitialDraftFormState(session.user.preferred_language || 'Hinglish'));
          return;
        }

        const recipe = await getRecipe(recipeId);
        const familyMembership = await getMyMembership(recipe.family_id);
        setMembership(familyMembership);
        applyRecipeToForm(recipe);
        setAiReviewConfirmed(false);
        const audioId = extractAudioIdFromReference(recipe.audio_reference);
        if (audioId && typeof getAudioExtraction === 'function') {
          try {
            const extraction = await getAudioExtraction(audioId);
            setAiExtraction(extraction.status === 'COMPLETED' ? extraction : null);
          } catch {
            setAiExtraction(null);
          }
        } else {
          setAiExtraction(null);
        }
      });
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        setNotFound(true);
      } else {
        setLoadError(
          err instanceof Error
            ? err.message
            : 'Unable to load recipe editor data from the backend.'
        );
      }
    } finally {
      setLoading(false);
    }
  }, [recipeId, applyRecipeToForm, location.state]);

  useEffect(() => {
    void loadEditor();
  }, [loadEditor]);

  const isOwner = membership?.role === 'OWNER';
  const isContributor = existingRecipe
    ? existingRecipe.contributor_id === currentUser?.user_id
    : true;
  const canEditFields = isCreateMode
    ? families.length > 0
    : Boolean(
        isOwner ||
          (isContributor &&
            existingRecipe &&
            (existingRecipe.status === 'DRAFT' || existingRecipe.status === 'FAILED'))
      );

  const handleFormChange = (
    updater: (prev: RecipeDraftFormState) => RecipeDraftFormState
  ) => {
    setForm((prev) => updater(prev));
    setFeedback(null);
  };

  const handleStartVoiceTipRecording = async () => {
    revokeTipFileUrl();
    setTipSelectedFile(null);
    setFeedback(null);
    if (tipFileInputRef.current) {
      tipFileInputRef.current.value = '';
    }
    await tipRecorder.startRecording();
  };

  const handleClearVoiceTip = () => {
    tipRecorder.resetRecording();
    revokeTipFileUrl();
    setTipSelectedFile(null);
    setFeedback(null);
    if (tipFileInputRef.current) {
      tipFileInputRef.current.value = '';
    }
  };

  const handleVoiceTipFileSelected = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    tipRecorder.resetRecording();
    revokeTipFileUrl();
    setFeedback(null);
    if (!file) {
      setTipSelectedFile(null);
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    tipSelectedFileUrlRef.current = objectUrl;
    setTipSelectedFileUrl(objectUrl);
    setTipSelectedFile(file);
  };

  const handleListenVoiceTip = () => {
    const audioEl = tipAudioPlayerRef.current;
    if (audioEl && typeof audioEl.play === 'function') {
      void Promise.resolve(audioEl.play()).catch(() => {
        // Native audio controls remain visible for playback.
      });
    }
  };

  const handleSave = async () => {
    if (saveInFlightRef.current) {
      return;
    }
    setFeedback(null);

    if (
      isCreateMode &&
      (tipRecorder.status === 'RECORDING' || tipRecorder.status === 'PAUSED')
    ) {
      setFeedback({
        type: 'error',
        message: 'Please stop your voice recording before saving the recipe.',
      });
      return;
    }

    let formData: ReturnType<typeof buildRecipeFormPayload>;
    try {
      formData = buildRecipeFormPayload(form);
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Please check your recipe inputs.',
      });
      return;
    }

    saveInFlightRef.current = true;
    setBusyAction('save');
    try {
      if (isCreateMode) {
        if (!selectedFamilyId) {
          throw new Error('Select a family space before saving a recipe draft.');
        }
        let persisted = await withDevSession(() =>
          createRecipe({
            family_id: selectedFamilyId,
            ...formData,
          })
        );

        let nextVoiceStatus: {
          kind: 'none' | 'cloud' | 'local-only';
          message?: string;
        } = { kind: 'none' };

        if (hasCompletedVoiceTip && activeVoiceTipFile) {
          if (!isCloudStorageEnabled) {
            nextVoiceStatus = {
              kind: 'local-only',
              message:
                'Your written recipe is saved in the family cookbook. Online voice storage is not turned on right now, so your voice tip can only be played on this device.',
            };
          } else {
            try {
              const confirmedAudio = await uploadAndConfirmRecipeAudio({
                familyId: selectedFamilyId,
                recipeId: persisted.recipe_id,
                file: prepareAudioFileForUpload(activeVoiceTipFile),
              });

              let transcriptSaved = false;
              try {
                let tx = await startAudioTranscription(confirmedAudio.audio_id, {
                  language_code:
                    formData.original_language === 'English' ? 'en-IN' : 'hi-IN',
                });
                let polls = 0;
                while (
                  (tx.status === 'PENDING' || tx.status === 'IN_PROGRESS') &&
                  polls < 10
                ) {
                  await new Promise((resolve) => window.setTimeout(resolve, 1000));
                  tx = await getAudioTranscription(confirmedAudio.audio_id);
                  polls += 1;
                }
                if (tx.status === 'COMPLETED' && tx.transcript_text?.trim()) {
                  transcriptSaved = true;
                }
              } catch {
                // Transcription is supplementary; manual recipe and uploaded voice clip remain saved.
              }

              try {
                persisted = await withDevSession(() => getRecipe(persisted.recipe_id));
              } catch {
                // Keep created recipe response if refresh fails.
              }

              nextVoiceStatus = {
                kind: 'cloud',
                message: transcriptSaved
                  ? 'Your recipe, voice recording, and spoken words are saved in the family cookbook.'
                  : 'Your recipe and voice recording are saved in the family cookbook.',
              };
            } catch {
              nextVoiceStatus = {
                kind: 'local-only',
                message:
                  'Your written recipe is saved in the family cookbook, but we could not upload the voice recording right now. You can still listen to it on this device.',
              };
            }
          }
        }

        setVoiceSaveStatus(nextVoiceStatus);
        setCreatedRecipe(persisted);
        setFeedback({
          type: 'success',
          message: 'Your recipe has been saved to the family cookbook!',
        });
      } else if (existingRecipe) {
        const { original_transcript: _ignored, ...updatePayload } = formData;
        const updated = await withDevSession(() =>
          updateRecipe(existingRecipe.recipe_id, updatePayload)
        );
        applyRecipeToForm(updated);
        setFeedback({
          type: 'success',
          message: `Saved changes to "${updated.title}".`,
        });
      }
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message:
          err instanceof Error ? err.message : 'Unable to save recipe to the backend.',
      });
    } finally {
      saveInFlightRef.current = false;
      setBusyAction(null);
    }
  };

  const handleTransition = async (targetStatus: RecipeStatus) => {
    if (!existingRecipe || saveInFlightRef.current) {
      return;
    }
    setFeedback(null);
    setBusyAction(`transition-${targetStatus}`);

    try {
      if (canEditFields && existingRecipe.status === 'DRAFT') {
        const { original_transcript: _ignored, ...updatePayload } = buildRecipeFormPayload(form);
        await withDevSession(() => updateRecipe(existingRecipe.recipe_id, updatePayload));
      }

      const transitioned = await withDevSession(() =>
        transitionRecipeStatus(existingRecipe.recipe_id, {
          target_status: targetStatus,
        })
      );
      applyRecipeToForm(transitioned);
      setFeedback({
        type: 'success',
        message: `Recipe status updated to ${transitioned.status}.`,
      });
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message:
          err instanceof Error
            ? err.message
            : 'Unable to transition recipe status.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDelete = async () => {
    if (!existingRecipe) {
      return;
    }
    setBusyAction('delete');
    setFeedback(null);
    try {
      await withDevSession(() => deleteRecipe(existingRecipe.recipe_id));
      navigate('/cookbook');
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message:
          err instanceof Error ? err.message : 'Unable to delete recipe.',
      });
      setConfirmingDelete(false);
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) {
    return (
      <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
        <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
        <span>Loading recipe editor...</span>
      </Card>
    );
  }

  if (notFound) {
    return <RecipeNotFound recipeId={recipeId} />;
  }

  if (loadError) {
    return (
      <Card className="mx-auto max-w-xl border-terracotta/40 py-8">
        <div className="flex items-start gap-3">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
          <div>
            <h1 className="font-serif text-xl font-semibold text-espresso">
              Could not load Recipe Editor
            </h1>
            <p className="mt-1 text-sm text-ink/75">{loadError}</p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Button variant="primary" onClick={() => void loadEditor()}>
                Try Again
              </Button>
              <Link to="/cookbook">
                <Button variant="outline">Back to Cookbook</Button>
              </Link>
            </div>
          </div>
        </div>
      </Card>
    );
  }

  if (isCreateMode && families.length === 0) {
    return (
      <Card className="mx-auto max-w-xl py-10 text-center">
        <h1 className="font-serif text-2xl font-semibold text-espresso">
          Create a Family Circle first
        </h1>
        <p className="mt-2 text-sm text-ink/75">
          Every recipe belongs to a family cookbook. Create or join a Family Circle before
          drafting a recipe.
        </p>
        <div className="mt-6">
          <Link to="/family">
            <Button variant="primary">Go to Family Circle</Button>
          </Link>
        </div>
      </Card>
    );
  }

  const currentStatus: RecipeStatus = existingRecipe?.status ?? 'DRAFT';
  const requiresHumanAiReview =
    Boolean(aiExtraction?.status === 'COMPLETED') &&
    (currentStatus === 'DRAFT' || currentStatus === 'APPROVED');
  const uncertainIngredientCount = form.ingredients.filter(
    (item) => item.certainty === 'INFERRED' || item.certainty === 'UNKNOWN'
  ).length;
  const publishBlockedByAiReview = requiresHumanAiReview && !aiReviewConfirmed;

  if (isCreateMode && createdRecipe) {
    return (
      <div className="mx-auto max-w-2xl py-6">
        <Card className="space-y-6 p-8 text-center sm:p-12" role="status">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-sage-light text-sage">
            <CheckCircle2 className="h-9 w-9" />
          </div>
          <div className="space-y-2">
            <h1 className="font-serif text-3xl font-semibold text-espresso">
              Your recipe has been saved to the family cookbook!
            </h1>
            <p className="text-lg text-ink/80">&ldquo;{createdRecipe.title}&rdquo;</p>
          </div>

          {voiceSaveStatus.kind !== 'none' ? (
            <div className="space-y-3 rounded-2xl border border-sand/50 bg-ivory/80 p-4 text-left">
              {voiceSaveStatus.message ? (
                <p className="text-base leading-relaxed text-espresso">
                  {voiceSaveStatus.message}
                </p>
              ) : null}
              {activeVoiceTipUrl ? (
                <audio
                  controls
                  src={activeVoiceTipUrl}
                  aria-label="Optional family story recording"
                  className="w-full"
                >
                  Your browser does not support audio playback.
                </audio>
              ) : null}
            </div>
          ) : null}

          <div className="flex flex-col items-center gap-3 pt-2">
            <Link to="/cookbook" className="w-full max-w-sm">
              <Button variant="primary" className="min-h-14 w-full rounded-2xl text-lg font-semibold">
                <BookOpen className="h-5 w-5" />
                View Family Cookbook
              </Button>
            </Link>
            <Link to={`/recipes/${createdRecipe.recipe_id}/edit`} className="w-full max-w-sm">
              <Button variant="outline" className="min-h-12 w-full rounded-2xl text-base">
                Edit Saved Recipe
              </Button>
            </Link>
            <Button
              variant="ghost"
              onClick={() => {
                setCreatedRecipe(null);
                setFeedback(null);
                setVoiceSaveStatus({ kind: 'none' });
                handleClearVoiceTip();
                setForm(
                  createInitialDraftFormState(currentUser?.preferred_language || 'Hinglish')
                );
              }}
              className="min-h-12 w-full max-w-sm rounded-2xl text-base"
            >
              Write Another Recipe
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  if (isCreateMode) {
    return (
      <div className="mx-auto max-w-3xl space-y-6 pb-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to="/add-recipe"
            className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso hover:text-terracotta"
          >
            <ArrowLeft className="h-5 w-5" />
            Back to Recipe Options
          </Link>
        </div>

        <div className="space-y-1">
          <h1 className="font-serif text-3xl font-semibold text-espresso sm:text-4xl">
            Write Your Recipe
          </h1>
          <p className="text-base text-ink/80">
            Add ingredients and cooking steps yourself. You can also record a special tip.
          </p>
        </div>

        {feedback ? (
          <div
            role={feedback.type === 'error' ? 'alert' : 'status'}
            className={`flex items-start gap-3 rounded-2xl border p-4 text-base ${
              feedback.type === 'error'
                ? 'border-terracotta/45 bg-terracotta/10 text-terracotta-dark'
                : 'border-sage/45 bg-sage-light text-espresso'
            }`}
          >
            {feedback.type === 'error' ? (
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
            ) : (
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-sage" />
            )}
            <p>{feedback.message}</p>
          </div>
        ) : null}

        <Card className="space-y-8 p-6 sm:p-10">
          {families.length > 1 ? (
            <div>
              <label htmlFor="editor-family" className="block text-base font-semibold text-espresso">
                Family cookbook
              </label>
              <select
                id="editor-family"
                value={selectedFamilyId}
                onChange={(e) => setSelectedFamilyId(e.target.value)}
                className="mt-2 min-h-12 w-full rounded-2xl border border-sand bg-ivory px-4 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
              >
                {families.map((fam) => (
                  <option key={fam.family_id} value={fam.family_id}>
                    {fam.family_name}
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          <div>
            <label htmlFor="editor-title" className="block text-base font-semibold text-espresso">
              Recipe name
            </label>
            <input
              id="editor-title"
              type="text"
              value={form.title}
              onChange={(e) =>
                handleFormChange((prev) => ({ ...prev, title: e.target.value }))
              }
              placeholder="For example: Aloo Paratha"
              className="mt-2 min-h-14 w-full rounded-2xl border border-sand bg-ivory px-4 py-3 font-serif text-xl text-espresso focus:border-terracotta focus:outline-none"
            />
          </div>

          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-serif text-2xl font-semibold text-espresso">Ingredients</h2>
              <Button
                variant="outline"
                onClick={() =>
                  handleFormChange((prev) => ({
                    ...prev,
                    ingredients: [...prev.ingredients, createEmptyIngredient()],
                  }))
                }
                className="min-h-11 rounded-xl px-4 py-2 text-base"
              >
                <Plus className="h-4 w-4" />
                Add Ingredient
              </Button>
            </div>

            {form.ingredients.length === 0 ? (
              <p className="rounded-2xl bg-ivory/80 p-4 text-base text-ink/75">
                No ingredients added yet.
              </p>
            ) : (
              <div className="space-y-3">
                {form.ingredients.map((item, idx) => (
                  <div
                    key={idx}
                    className="space-y-3 rounded-2xl border border-sand/50 bg-ivory/75 p-4"
                  >
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label
                          htmlFor={`write-ing-name-${idx}`}
                          className="block text-sm font-medium text-espresso"
                        >
                          Ingredient {idx + 1}
                        </label>
                        <input
                          id={`write-ing-name-${idx}`}
                          type="text"
                          value={item.name}
                          onChange={(e) =>
                            handleFormChange((prev) => ({
                              ...prev,
                              ingredients: prev.ingredients.map((ing, i) =>
                                i === idx ? { ...ing, name: e.target.value } : ing
                              ),
                            }))
                          }
                          placeholder="For example: Whole wheat flour"
                          className="mt-1 min-h-12 w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor={`write-ing-qty-${idx}`}
                          className="block text-sm font-medium text-espresso"
                        >
                          Amount (optional)
                        </label>
                        <input
                          id={`write-ing-qty-${idx}`}
                          type="text"
                          value={item.quantity}
                          onChange={(e) =>
                            handleFormChange((prev) => ({
                              ...prev,
                              ingredients: prev.ingredients.map((ing, i) =>
                                i === idx ? { ...ing, quantity: e.target.value } : ing
                              ),
                            }))
                          }
                          placeholder="Optional (e.g., andaaz se)"
                          className="mt-1 min-h-12 w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                        />
                      </div>
                    </div>
                    <div className="flex justify-end">
                      <Button
                        variant="ghost"
                        onClick={() =>
                          handleFormChange((prev) => ({
                            ...prev,
                            ingredients: prev.ingredients.filter((_, i) => i !== idx),
                          }))
                        }
                        className="px-3 py-1.5 text-sm text-terracotta hover:bg-terracotta/10"
                      >
                        <Trash2 className="h-4 w-4" />
                        Remove
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-serif text-2xl font-semibold text-espresso">
                Cooking Instructions
              </h2>
              <Button
                variant="outline"
                onClick={() =>
                  handleFormChange((prev) => ({
                    ...prev,
                    instructions: renumberInstructions([
                      ...prev.instructions,
                      { stepNumber: prev.instructions.length + 1, instruction: '' },
                    ]),
                  }))
                }
                className="min-h-11 rounded-xl px-4 py-2 text-base"
              >
                <Plus className="h-4 w-4" />
                Add Step
              </Button>
            </div>

            {form.instructions.length === 0 ? (
              <p className="rounded-2xl bg-ivory/80 p-4 text-base text-ink/75">
                No cooking steps added yet.
              </p>
            ) : (
              <div className="space-y-3">
                {form.instructions.map((step, idx) => (
                  <div
                    key={step.stepNumber}
                    className="space-y-2 rounded-2xl border border-sand/50 bg-ivory/75 p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <label
                        htmlFor={`write-step-${idx}`}
                        className="text-sm font-semibold text-espresso"
                      >
                        Step {step.stepNumber}
                      </label>
                      <Button
                        variant="ghost"
                        onClick={() =>
                          handleFormChange((prev) => ({
                            ...prev,
                            instructions: renumberInstructions(
                              prev.instructions.filter((_, i) => i !== idx)
                            ),
                          }))
                        }
                        className="px-3 py-1 text-sm text-terracotta hover:bg-terracotta/10"
                      >
                        <Trash2 className="h-4 w-4" />
                        Remove
                      </Button>
                    </div>
                    <textarea
                      id={`write-step-${idx}`}
                      rows={3}
                      value={step.instruction}
                      onChange={(e) =>
                        handleFormChange((prev) => ({
                          ...prev,
                          instructions: prev.instructions.map((s, i) =>
                            i === idx ? { ...s, instruction: e.target.value } : s
                          ),
                        }))
                      }
                      placeholder="Write this cooking step..."
                      className="w-full rounded-xl border border-sand bg-paper px-3.5 py-2.5 text-base text-ink focus:border-terracotta focus:outline-none"
                    />
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <label htmlFor="editor-story" className="block text-base font-semibold text-espresso">
              Family story or tip <span className="font-normal text-ink/60">(optional)</span>
            </label>
            <textarea
              id="editor-story"
              rows={3}
              value={form.familyStory}
              onChange={(e) =>
                handleFormChange((prev) => ({ ...prev, familyStory: e.target.value }))
              }
              placeholder="When does your family enjoy this dish, or any special tip?"
              className="mt-2 w-full rounded-2xl border border-sand bg-ivory px-4 py-3 text-base text-ink focus:border-terracotta focus:outline-none"
            />
          </div>

          <section className="space-y-4 rounded-2xl border border-sand/60 bg-ivory/75 p-5 sm:p-6">
            <div className="space-y-1">
              <h2 className="font-serif text-xl font-semibold text-espresso sm:text-2xl">
                Record a special tip or family story.
              </h2>
              <p className="text-base text-ink/75">
                Optional — add a short voice note in your own voice. Your written ingredients and
                steps will stay exactly as you wrote them.
              </p>
            </div>

            {tipRecorder.error ? (
              <div
                role="alert"
                className="flex items-start gap-3 rounded-2xl border border-terracotta/40 bg-terracotta/10 p-4 text-base text-espresso"
              >
                <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
                <p>{tipRecorder.error}</p>
              </div>
            ) : null}

            {tipRecorder.status === 'RECORDING' ? (
              <div className="flex flex-col items-center space-y-4 rounded-2xl border border-terracotta/30 bg-paper p-5 text-center">
                <div className="inline-flex items-center gap-2 rounded-full bg-terracotta/15 px-4 py-1.5 text-base font-semibold text-terracotta">
                  <span
                    aria-hidden="true"
                    className="h-3 w-3 animate-pulse rounded-full bg-terracotta"
                  />
                  Recording...
                </div>
                <p
                  className="font-mono text-3xl font-semibold tracking-wider text-espresso"
                  aria-live="polite"
                >
                  {formatRecordingDuration(tipRecorder.durationSeconds)}
                </p>
                <Button
                  variant="secondary"
                  onClick={tipRecorder.stopRecording}
                  className="min-h-14 w-full max-w-xs rounded-2xl px-6 py-3 text-lg font-semibold"
                >
                  <Square className="h-5 w-5" />
                  Stop Recording
                </Button>
              </div>
            ) : hasCompletedVoiceTip ? (
              <div className="space-y-4 rounded-2xl border border-sage/40 bg-paper p-5">
                <div className="inline-flex items-center gap-2 rounded-full bg-sage-light px-4 py-1.5 text-sm font-medium text-sage">
                  <CheckCircle2 className="h-4 w-4" />
                  Voice recording ready
                  {tipRecorder.durationSeconds > 0
                    ? ` (${formatRecordingDuration(tipRecorder.durationSeconds)})`
                    : ''}
                </div>

                {activeVoiceTipUrl ? (
                  <div className="space-y-3">
                    <Button
                      variant="outline"
                      onClick={handleListenVoiceTip}
                      className="min-h-12 w-full rounded-xl px-5 py-2.5 text-base font-semibold sm:w-auto"
                    >
                      <Volume2 className="h-5 w-5 text-terracotta" />
                      Listen to Recording
                    </Button>
                    <audio
                      ref={tipAudioPlayerRef}
                      controls
                      src={activeVoiceTipUrl}
                      aria-label="Optional family story recording"
                      className="w-full"
                    >
                      Your browser does not support audio playback.
                    </audio>
                  </div>
                ) : null}

                <div className="flex flex-wrap gap-3">
                  {tipRecorder.isSupported ? (
                    <Button
                      variant="outline"
                      onClick={() => void handleStartVoiceTipRecording()}
                      className="min-h-11 rounded-xl px-4 py-2 text-base"
                    >
                      <RotateCcw className="h-4 w-4" />
                      Record Again
                    </Button>
                  ) : null}
                  <Button
                    variant="ghost"
                    onClick={handleClearVoiceTip}
                    className="min-h-11 rounded-xl px-4 py-2 text-base text-terracotta hover:bg-terracotta/10"
                  >
                    <Trash2 className="h-4 w-4" />
                    Remove Recording
                  </Button>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-start gap-3">
                {tipRecorder.isSupported ? (
                  <Button
                    variant="outline"
                    onClick={() => void handleStartVoiceTipRecording()}
                    className="min-h-14 rounded-2xl border-terracotta/50 bg-paper px-6 py-3 text-base font-semibold text-espresso hover:bg-ivory-dark"
                  >
                    <Mic className="h-5 w-5 text-terracotta" />
                    Start Recording
                  </Button>
                ) : (
                  <p className="text-base text-espresso">
                    Live microphone recording is not available on this device.
                  </p>
                )}

                <label
                  htmlFor="write-recipe-voice-tip"
                  className="cursor-pointer text-sm font-medium text-espresso/80 underline decoration-sand underline-offset-4 hover:text-terracotta"
                >
                  Or choose a saved audio recording
                  <input
                    ref={tipFileInputRef}
                    id="write-recipe-voice-tip"
                    type="file"
                    accept="audio/*"
                    onChange={handleVoiceTipFileSelected}
                    className="sr-only"
                  />
                </label>
              </div>
            )}
          </section>

          <div className="border-t border-sand/40 pt-6">
            <Button
              variant="primary"
              disabled={busyAction !== null || families.length === 0}
              onClick={() => void handleSave()}
              className="min-h-16 w-full rounded-2xl px-8 py-4 text-lg font-semibold sm:text-xl"
            >
              {busyAction === 'save' ? (
                <Loader2 className="h-5 w-5 animate-spin" />
              ) : (
                <Save className="h-5 w-5" />
              )}
              {busyAction === 'save' ? 'Saving Recipe...' : 'Save Recipe'}
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div>
        <Link
          to={existingRecipe ? `/recipes/${existingRecipe.recipe_id}` : '/cookbook'}
          className="mb-4 inline-flex items-center gap-1.5 text-sm font-medium text-espresso/80 transition-colors hover:text-terracotta"
        >
          <ArrowLeft className="h-4 w-4" />
          {existingRecipe ? 'Back to Recipe Details' : 'Back to Cookbook'}
        </Link>

        <PageHeader
          title={isCreateMode ? 'Draft a Recipe' : 'Recipe Editor'}
          subtitle={
            isCreateMode
              ? 'Manually enter a family recipe using this structured form while preserving phrases like "thoda sa" and "andaaz se".'
              : `Editing "${existingRecipe?.title ?? ''}" while keeping original transcript and audio references intact.`
          }
          actions={
            <>
              {isCreateMode ? (
                <Link to="/record">
                  <Button variant="outline">
                    <Mic className="h-4 w-4" />
                    Record a Recipe Instead
                  </Button>
                </Link>
              ) : null}

              {existingRecipe ? (
                <Link to={`/recipes/${existingRecipe.recipe_id}`}>
                  <Button variant="outline">
                    <Eye className="h-4 w-4" />
                    View Details
                  </Button>
                </Link>
              ) : null}

              <Button
                variant={isCreateMode ? 'primary' : 'outline'}
                disabled={!canEditFields || busyAction !== null}
                onClick={() => void handleSave()}
              >
                {busyAction === 'save' ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Save className="h-4 w-4" />
                )}
                {isCreateMode ? 'Save Draft' : 'Save Changes'}
              </Button>

              {existingRecipe && isOwner && currentStatus === 'DRAFT' ? (
                <Button
                  variant="outline"
                  disabled={busyAction !== null || publishBlockedByAiReview}
                  onClick={() => void handleTransition('APPROVED')}
                >
                  Approve
                </Button>
              ) : null}

              {existingRecipe &&
              isOwner &&
              (currentStatus === 'DRAFT' || currentStatus === 'APPROVED') ? (
                <Button
                  variant="primary"
                  disabled={busyAction !== null || publishBlockedByAiReview}
                  onClick={() => void handleTransition('PUBLISHED')}
                >
                  <Send className="h-4 w-4" />
                  Publish
                </Button>
              ) : null}

              {existingRecipe && isOwner && currentStatus === 'PUBLISHED' ? (
                <Button
                  variant="outline"
                  disabled={busyAction !== null}
                  onClick={() => void handleTransition('DRAFT')}
                >
                  Unpublish to Draft
                </Button>
              ) : null}
            </>
          }
        />

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="rounded-full bg-sage-light px-3 py-1 font-semibold text-sage">
            Status: {currentStatus}
          </span>
          <span className="rounded-full border border-sand/40 bg-paper px-3 py-1 text-espresso">
            Language: {form.originalLanguage}
          </span>
          {existingRecipe ? (
            <span className="rounded-full border border-sand/40 bg-paper px-3 py-1 text-espresso">
              Contributor: {existingRecipe.contributor_name ?? 'Family Member'}
            </span>
          ) : null}
        </div>
      </div>

      {requiresHumanAiReview ? (
        <div
          role="note"
          className="space-y-3 rounded-2xl border border-sand bg-sand/15 p-4 text-sm text-espresso"
        >
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
            <div className="space-y-1">
              <p className="font-semibold">
                AI-Extracted Draft — Manual Family Review Required Before Approval
              </p>
              <p className="text-xs leading-relaxed text-ink/80">
                This recipe draft was generated from your voice transcript using Amazon Bedrock (
                <code>{aiExtraction?.model_id}</code>).{' '}
                {uncertainIngredientCount > 0
                  ? `${uncertainIngredientCount} ingredient(s) are currently marked INFERRED or UNKNOWN.`
                  : 'Verify all approximate quantities, phrases, and instructions against the preserved transcript and audio before publishing.'}
              </p>
            </div>
          </div>

          {aiExtraction?.structured_recipe?.cooking_tips &&
          aiExtraction.structured_recipe.cooking_tips.length > 0 ? (
            <div className="rounded-xl border border-sand/40 bg-paper p-3 text-xs">
              <p className="font-semibold text-espresso">Extracted Cooking Tips</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink/75">
                {aiExtraction.structured_recipe.cooking_tips.map((tip, idx) => (
                  <li key={idx}>{tip}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <label className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-sand/50 bg-paper px-3 py-2 text-xs font-medium text-espresso">
            <input
              type="checkbox"
              checked={aiReviewConfirmed}
              onChange={(event) => setAiReviewConfirmed(event.target.checked)}
              className="h-4 w-4 accent-terracotta"
            />
            I have manually reviewed the AI-extracted ingredients, uncertain measurements, and steps.
          </label>
        </div>
      ) : null}

      {!canEditFields && existingRecipe ? (
        <div
          role="note"
          className="flex items-start gap-3 rounded-2xl border border-sand/60 bg-paper px-4 py-3.5 text-sm text-espresso"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
          <p>
            Read-only view: Contributors can only edit their own recipes in{' '}
            <code>DRAFT</code> or <code>FAILED</code> status. Only the family owner can edit or
            transition approved/published recipes.
          </p>
        </div>
      ) : null}

      {existingRecipe && !isOwner && currentStatus === 'DRAFT' && isContributor ? (
        <div
          role="note"
          className="flex items-start gap-3 rounded-2xl border border-sand/60 bg-paper px-4 py-3.5 text-xs text-espresso sm:text-sm"
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
          <p>
            You can edit and save your draft below. Only the family owner can approve or publish
            recipes to the shared family cookbook.
          </p>
        </div>
      ) : null}

      {feedback ? (
        <div
          role={feedback.type === 'error' ? 'alert' : 'status'}
          className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3.5 text-sm ${
            feedback.type === 'error'
              ? 'border-terracotta/40 bg-terracotta/10 text-terracotta-dark'
              : 'border-sage/40 bg-sage-light text-espresso'
          }`}
        >
          <div className="flex items-start gap-3">
            {feedback.type === 'error' ? (
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            ) : (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
            )}
            <p>{feedback.message}</p>
          </div>
          {feedback.type === 'success' ? (
            <Link
              to="/cookbook"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-terracotta hover:underline"
            >
              <BookOpen className="h-3.5 w-3.5" />
              View in My Cookbook
            </Link>
          ) : null}
        </div>
      ) : null}

      <div className="grid gap-8 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-8">
          <RecipeDraftFormFields
            form={form}
            onChange={handleFormChange}
            disabled={!canEditFields}
            families={families}
            selectedFamilyId={selectedFamilyId}
            onFamilyChange={setSelectedFamilyId}
            showFamilySelector={isCreateMode}
            showLanguageSelect
          />

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <div>
              {existingRecipe && canEditFields ? (
                confirmingDelete ? (
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      disabled={busyAction !== null}
                      onClick={() => void handleDelete()}
                    >
                      Confirm Delete
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => setConfirmingDelete(false)}
                    >
                      Cancel
                    </Button>
                  </div>
                ) : (
                  <Button
                    variant="ghost"
                    onClick={() => setConfirmingDelete(true)}
                    className="text-terracotta hover:bg-terracotta/10"
                  >
                    <Trash2 className="h-4 w-4" />
                    Delete Recipe
                  </Button>
                )
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant={isCreateMode ? 'primary' : 'outline'}
                disabled={!canEditFields || busyAction !== null}
                onClick={() => void handleSave()}
              >
                <Save className="h-4 w-4" />
                {isCreateMode ? 'Save Draft' : 'Save Changes'}
              </Button>
              {existingRecipe &&
              isOwner &&
              (currentStatus === 'DRAFT' || currentStatus === 'APPROVED') ? (
                <Button
                  variant="primary"
                  disabled={busyAction !== null || publishBlockedByAiReview}
                  onClick={() => void handleTransition('PUBLISHED')}
                >
                  <Send className="h-4 w-4" />
                  Publish
                </Button>
              ) : null}
            </div>
          </div>
        </div>

        <aside className="space-y-6 lg:col-span-4">
          <Card>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-espresso/75">
              <Info className="h-4 w-4 text-terracotta" />
              Original Transcript
            </div>
            <p className="mt-1 text-xs text-ink/60">
              {isCreateMode
                ? `Optional transcript note in ${form.originalLanguage}`
                : `Preserved reference in ${form.originalLanguage}`}
            </p>
            {isCreateMode ? (
              <textarea
                rows={5}
                aria-label="Original transcript"
                value={form.originalTranscript}
                onChange={(e) =>
                  handleFormChange((prev) => ({
                    ...prev,
                    originalTranscript: e.target.value,
                  }))
                }
                placeholder="Optional spoken notes as remembered..."
                className="mt-3 w-full rounded-xl border border-sand/50 bg-ivory/75 p-3 text-sm text-ink focus:border-terracotta focus:outline-none"
              />
            ) : existingRecipe?.original_transcript ? (
              <blockquote className="mt-4 rounded-xl border border-sand/40 bg-ivory/75 p-4 text-sm italic leading-relaxed text-ink/85">
                &ldquo;{existingRecipe.original_transcript}&rdquo;
              </blockquote>
            ) : (
              <p className="mt-3 rounded-xl border border-sand/40 bg-ivory/70 p-3.5 text-xs text-ink/70">
                No original transcript was stored for this recipe.
              </p>
            )}
          </Card>

          <Card>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-espresso/75">
              {existingRecipe?.audio_reference ? (
                <Volume2 className="h-4 w-4 text-terracotta" />
              ) : (
                <VolumeX className="h-4 w-4 text-ink/50" />
              )}
              Original Audio Reference
            </div>
            {existingRecipe?.audio_reference ? (
              <p className="mt-3 break-all rounded-xl border border-sand/40 bg-ivory/70 p-3.5 font-mono text-xs text-ink/80">
                {existingRecipe.audio_reference}
              </p>
            ) : (
              <p className="mt-3 rounded-xl border border-sand/40 bg-ivory/70 p-3.5 text-xs leading-relaxed text-ink/70">
                No audio file is attached yet. Original voice references stay preserved read-only
                when recorded with cloud audio storage.
              </p>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}

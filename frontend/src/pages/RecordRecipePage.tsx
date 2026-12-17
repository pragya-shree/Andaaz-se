import { ChangeEvent, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileAudio,
  Loader2,
  Mic,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Square,
  Upload,
  Volume2,
} from 'lucide-react';
import { AudioTranscriptionPanel } from '@/components/AudioTranscriptionPanel';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { PageHeader } from '@/components/ui/PageHeader';
import { RecordingStatus, useAudioRecorder } from '@/hooks/useAudioRecorder';
import { useApiHealth } from '@/hooks/useApiHealth';
import { ApiError } from '@/services/api';
import {
  formatFileSize,
  formatRecordingDuration,
  prepareAudioFileForUpload,
} from '@/services/audioHelpers';
import { uploadAndConfirmRecipeAudio } from '@/services/audioService';
import { withDevSession } from '@/services/devAuth';
import { listFamilies } from '@/services/familyService';
import { createRecipe, listRecipes } from '@/services/recipeService';
import { ApiFamily, ApiRecipe, AudioRecordingResponse } from '@/types/api';

type RecordingLanguage = 'Hindi' | 'English' | 'Hinglish';
type DraftTargetMode = 'new' | 'existing';
type UploadPhase = 'idle' | 'creating_draft' | 'uploading' | 'confirming' | 'confirmed' | 'error';

const RECORDING_LANGUAGES: Array<{
  value: RecordingLanguage;
  hint: string;
}> = [
  { value: 'Hindi', hint: 'Pure Hindi voice storytelling' },
  { value: 'Hinglish', hint: 'Natural Hindi & English mix' },
  { value: 'English', hint: 'English narration with family terms' },
];

const statusBadgeStyles: Record<RecordingStatus, string> = {
  IDLE: 'bg-ivory-dark text-ink/75 border-sand/50',
  RECORDING: 'bg-terracotta/15 text-terracotta border-terracotta/40',
  PAUSED: 'bg-sand/30 text-espresso border-sand',
  COMPLETED: 'bg-sage/20 text-sage border-sage/40',
};

const EDITABLE_STATUSES = new Set(['UPLOADING', 'DRAFT', 'FAILED']);

function describeUploadFailure(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return 'AWS S3 audio storage is not configured on the backend yet. Your recording remains available as a local browser preview below, and no cloud upload occurred.';
    }
    if (err.status === 401) {
      return 'Your session has expired. Please sign in again before uploading a family recording.';
    }
    if (err.status === 403) {
      return err.detail || 'You do not have permission to attach audio to this recipe.';
    }
    if (err.status === 409) {
      return err.detail || 'This upload could not be confirmed. You can retry the upload cleanly.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'An unexpected error occurred while uploading the audio recording.';
}

export function RecordRecipePage() {
  const { health } = useApiHealth();
  const isS3Configured =
    health?.aws_mode === 's3-configured' || health?.aws_mode === 'cognito-and-s3-configured';

  const recorder = useAudioRecorder();

  const [language, setLanguage] = useState<RecordingLanguage>('Hinglish');
  const [recipeTitle, setRecipeTitle] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedFileUrl, setSelectedFileUrl] = useState<string | null>(null);
  const selectedFileUrlRef = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [activeFamily, setActiveFamily] = useState<ApiFamily | null>(null);
  const [editableRecipes, setEditableRecipes] = useState<ApiRecipe[]>([]);
  const [contextLoading, setContextLoading] = useState(true);
  const [contextError, setContextError] = useState<string | null>(null);

  const [draftTargetMode, setDraftTargetMode] = useState<DraftTargetMode>('new');
  const [selectedRecipeId, setSelectedRecipeId] = useState<string>('');
  const createdDraftIdRef = useRef<string | null>(null);

  const [uploadPhase, setUploadPhase] = useState<UploadPhase>('idle');
  const [uploadPercent, setUploadPercent] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [confirmedRecording, setConfirmedRecording] = useState<AudioRecordingResponse | null>(null);
  const [confirmedRecipeId, setConfirmedRecipeId] = useState<string | null>(null);
  const isSubmittingRef = useRef(false);

  const revokeSelectedFileUrl = () => {
    if (selectedFileUrlRef.current) {
      URL.revokeObjectURL(selectedFileUrlRef.current);
      selectedFileUrlRef.current = null;
    }
    setSelectedFileUrl(null);
  };

  useEffect(() => {
    return () => {
      if (selectedFileUrlRef.current) {
        URL.revokeObjectURL(selectedFileUrlRef.current);
        selectedFileUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let active = true;
    async function loadFamilyContext() {
      setContextLoading(true);
      setContextError(null);
      try {
        const result = await withDevSession(async () => {
          const families = await listFamilies();
          const primaryFamily = families[0] ?? null;
          if (!primaryFamily) {
            return { primaryFamily: null, drafts: [] as ApiRecipe[] };
          }
          const recipeList = await listRecipes({ family_id: primaryFamily.family_id, limit: 50 });
          const drafts = recipeList.items.filter((item) => EDITABLE_STATUSES.has(item.status));
          return { primaryFamily, drafts };
        });
        if (!active) return;
        setActiveFamily(result.primaryFamily);
        setEditableRecipes(result.drafts);
        if (result.drafts.length > 0) {
          setSelectedRecipeId((prev) => prev || result.drafts[0].recipe_id);
        }
      } catch (err) {
        if (!active) return;
        setContextError(
          err instanceof Error ? err.message : 'Unable to load your family kitchen context.'
        );
      } finally {
        if (active) {
          setContextLoading(false);
        }
      }
    }
    void loadFamilyContext();
    return () => {
      active = false;
    };
  }, []);

  const activeAudioFile = useMemo(
    () => selectedFile ?? recorder.recordedFile,
    [selectedFile, recorder.recordedFile]
  );

  const activePreviewUrl = selectedFile ? selectedFileUrl : recorder.previewUrl;
  const activeSourceLabel = selectedFile
    ? 'Uploaded audio file'
    : recorder.recordedFile
      ? 'Live microphone recording'
      : null;

  const isUploading =
    uploadPhase === 'creating_draft' ||
    uploadPhase === 'uploading' ||
    uploadPhase === 'confirming';

  const clearUploadFeedback = () => {
    setUploadPhase('idle');
    setUploadPercent(0);
    setUploadError(null);
    setConfirmedRecording(null);
    setConfirmedRecipeId(null);
  };

  const handleStartRecording = async () => {
    clearUploadFeedback();
    revokeSelectedFileUrl();
    setSelectedFile(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    await recorder.startRecording(recipeTitle);
  };

  const handleResetAll = () => {
    recorder.resetRecording();
    revokeSelectedFileUrl();
    setSelectedFile(null);
    createdDraftIdRef.current = null;
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    clearUploadFeedback();
  };

  const handleFileSelected = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    clearUploadFeedback();
    recorder.resetRecording();
    revokeSelectedFileUrl();
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    selectedFileUrlRef.current = objectUrl;
    setSelectedFileUrl(objectUrl);
    setSelectedFile(file);
  };

  const handleUploadAndSave = async () => {
    if (isSubmittingRef.current || !activeAudioFile || !activeFamily) {
      return;
    }

    isSubmittingRef.current = true;
    setUploadError(null);
    setConfirmedRecording(null);
    setConfirmedRecipeId(null);
    setUploadPercent(0);

    try {
      let targetRecipeId: string | undefined;

      if (draftTargetMode === 'existing' && selectedRecipeId) {
        targetRecipeId = selectedRecipeId;
      } else if (createdDraftIdRef.current) {
        // Reuse the draft created in an earlier failed upload attempt to prevent duplicates.
        targetRecipeId = createdDraftIdRef.current;
      } else {
        setUploadPhase('creating_draft');
        const createdDraft = await createRecipe({
          family_id: activeFamily.family_id,
          title: recipeTitle.trim() || 'Untitled Spoken Recipe',
          original_language: language,
          ingredients: [],
          instructions: [],
        });
        createdDraftIdRef.current = createdDraft.recipe_id;
        targetRecipeId = createdDraft.recipe_id;
        setEditableRecipes((prev) => [createdDraft, ...prev]);
      }

      setUploadPhase('uploading');
      const uploadReadyFile = prepareAudioFileForUpload(activeAudioFile);

      const confirmed = await uploadAndConfirmRecipeAudio({
        familyId: activeFamily.family_id,
        recipeId: targetRecipeId,
        file: uploadReadyFile,
        onProgress: (progress) => {
          setUploadPercent(progress.percent);
          if (progress.percent >= 100) {
            setUploadPhase('confirming');
          }
        },
      });

      setUploadPhase('confirmed');
      setUploadPercent(100);
      setConfirmedRecording(confirmed);
      setConfirmedRecipeId(confirmed.recipe_id ?? targetRecipeId ?? null);
      createdDraftIdRef.current = null;
    } catch (err) {
      setUploadPhase('error');
      setUploadError(describeUploadFailure(err));
    } finally {
      isSubmittingRef.current = false;
    }
  };

  return (
    <div>
      <PageHeader
        title="Preserve a Family Recipe"
        subtitle="Some dishes live only in spoken memories — a pinch of haldi, a splash of ghee, the sound of someone you love explaining how it’s always been done. Record their voice so future generations never lose the andaaz."
        actions={
          <Link to="/cookbook">
            <Button variant="outline">Back to Cookbook</Button>
          </Link>
        }
      />

      {!isS3Configured ? (
        <div
          className="mb-6 flex items-start gap-3 rounded-xl border border-sand bg-sand/15 px-4 py-3 text-sm text-espresso"
          role="status"
        >
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
          <div>
            <p className="font-medium">Local browser preview mode (AWS S3 is not configured)</p>
            <p className="mt-0.5 text-xs text-ink/75">
              You can record with your browser microphone or pick an audio file for local playback
              preview. Cloud storage upload requires AWS S3 configuration on the backend;
              transcription and AI structuring are reserved for a later phase.
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-7">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sand/30 pb-4">
              <div className="flex items-center gap-3">
                <span className="flex h-11 w-11 items-center justify-center rounded-full bg-terracotta/12 text-terracotta">
                  <Mic className="h-5 w-5" />
                </span>
                <div>
                  <h2 className="font-serif text-xl font-semibold text-espresso">
                    Voice Recorder
                  </h2>
                  <p className="text-xs text-ink/65">
                    Microphone access is requested only when you click Start Recording
                  </p>
                </div>
              </div>

              <span
                className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-wider ${statusBadgeStyles[recorder.status]}`}
              >
                {recorder.status}
              </span>
            </div>

            {!recorder.isSupported ? (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-xl border border-terracotta/30 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                <p>
                  Live microphone recording is not supported in this browser environment. Use the
                  audio file uploader below to attach an existing recording.
                </p>
              </div>
            ) : null}

            {recorder.error ? (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-xl border border-terracotta/35 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                <p>{recorder.error}</p>
              </div>
            ) : null}

            <div className="my-6 flex flex-col items-center rounded-2xl border border-sand/35 bg-ivory/75 px-6 py-8 text-center">
              <p className="text-xs font-medium uppercase tracking-widest text-ink/55">
                Elapsed Time
              </p>
              <p
                className="mt-2 font-mono text-4xl font-semibold tracking-wider text-espresso sm:text-5xl"
                aria-live="polite"
              >
                {formatRecordingDuration(recorder.durationSeconds)}
              </p>
              <p className="mt-2 text-xs text-ink/70">
                {recorder.status === 'IDLE' &&
                  'Press Start Recording when you are ready to capture the recipe.'}
                {recorder.status === 'RECORDING' &&
                  'Listening in the kitchen… speak naturally in your family’s own words.'}
                {recorder.status === 'PAUSED' &&
                  'Recording paused. Resume anytime or stop to review your recording.'}
                {recorder.status === 'COMPLETED' &&
                  'Microphone recording finished and ready for local preview or upload.'}
              </p>

              <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
                {recorder.status === 'IDLE' || recorder.status === 'COMPLETED' ? (
                  <Button
                    variant="primary"
                    onClick={() => void handleStartRecording()}
                    disabled={!recorder.isSupported || isUploading}
                  >
                    <Mic className="h-4 w-4" />
                    {recorder.status === 'COMPLETED' ? 'Record Again' : 'Start Recording'}
                  </Button>
                ) : null}

                {recorder.status === 'RECORDING' ? (
                  <>
                    <Button variant="outline" onClick={recorder.pauseRecording}>
                      <Pause className="h-4 w-4" />
                      Pause
                    </Button>
                    <Button variant="secondary" onClick={recorder.stopRecording}>
                      <Square className="h-4 w-4" />
                      Stop Recording
                    </Button>
                  </>
                ) : null}

                {recorder.status === 'PAUSED' ? (
                  <>
                    <Button variant="primary" onClick={recorder.resumeRecording}>
                      <Play className="h-4 w-4" />
                      Resume
                    </Button>
                    <Button variant="secondary" onClick={recorder.stopRecording}>
                      <Square className="h-4 w-4" />
                      Stop Recording
                    </Button>
                  </>
                ) : null}

                {recorder.status !== 'IDLE' || activeAudioFile ? (
                  <Button variant="ghost" onClick={handleResetAll} disabled={isUploading}>
                    <RotateCcw className="h-4 w-4" />
                    Reset
                  </Button>
                ) : null}
              </div>
            </div>

            <div className="border-t border-sand/30 pt-5">
              <label
                htmlFor="recipe-audio-upload"
                className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-sand bg-ivory/60 px-4 py-5 text-center transition-colors hover:border-terracotta/60 hover:bg-ivory"
              >
                <Upload className="h-5 w-5 text-terracotta" />
                <span className="mt-2 text-sm font-medium text-espresso">
                  Or upload an existing audio recording
                </span>
                <span className="mt-0.5 text-xs text-ink/60">
                  Supports MP3, WAV, M4A, OGG, or WebM voice memos (up to 25 MB)
                </span>
                <input
                  ref={fileInputRef}
                  id="recipe-audio-upload"
                  type="file"
                  accept="audio/*"
                  onChange={handleFileSelected}
                  disabled={isUploading}
                  className="sr-only"
                />
              </label>

              {activeAudioFile ? (
                <div className="mt-4 space-y-3 rounded-xl border border-sage/35 bg-sage/10 p-4 text-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5 text-espresso">
                      <FileAudio className="h-4 w-4 shrink-0 text-sage" />
                      <div>
                        <p className="font-medium">{activeAudioFile.name}</p>
                        <p className="text-xs text-ink/65">
                          {activeSourceLabel} · {formatFileSize(activeAudioFile.size)}
                        </p>
                      </div>
                    </div>
                  </div>

                  {activePreviewUrl ? (
                    <div className="pt-1">
                      <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-espresso/80">
                        <Volume2 className="h-3.5 w-3.5 text-sage" />
                        Local audio preview {confirmedRecording ? '(also saved to S3)' : '(not yet saved to cloud)'}
                      </div>
                      <audio controls src={activePreviewUrl} className="w-full">
                        Your browser does not support audio playback.
                      </audio>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <h2 className="font-serif text-xl font-semibold text-espresso">
              Recipe Context &amp; Draft Destination
            </h2>
            <div className="mt-4 space-y-5">
              <div>
                <p className="mb-2 text-sm font-medium text-espresso">Save audio to</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    onClick={() => setDraftTargetMode('new')}
                    disabled={isUploading}
                    className={`rounded-xl border p-3 text-left text-sm transition-colors ${
                      draftTargetMode === 'new'
                        ? 'border-terracotta bg-terracotta/10 text-espresso'
                        : 'border-sand/45 bg-ivory/60 text-ink/75 hover:border-sand'
                    }`}
                  >
                    <p className="font-semibold">Create new recipe draft</p>
                    <p className="mt-0.5 text-xs text-ink/65">
                      Creates a draft in {activeFamily?.family_name ?? 'your family kitchen'}
                    </p>
                  </button>

                  <button
                    type="button"
                    onClick={() => setDraftTargetMode('existing')}
                    disabled={isUploading || editableRecipes.length === 0}
                    className={`rounded-xl border p-3 text-left text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                      draftTargetMode === 'existing'
                        ? 'border-terracotta bg-terracotta/10 text-espresso'
                        : 'border-sand/45 bg-ivory/60 text-ink/75 hover:border-sand'
                    }`}
                  >
                    <p className="font-semibold">Attach to existing draft</p>
                    <p className="mt-0.5 text-xs text-ink/65">
                      {editableRecipes.length > 0
                        ? `${editableRecipes.length} editable draft${editableRecipes.length === 1 ? '' : 's'} available`
                        : 'No editable drafts in family yet'}
                    </p>
                  </button>
                </div>
              </div>

              {draftTargetMode === 'existing' && editableRecipes.length > 0 ? (
                <div>
                  <label
                    htmlFor="target-draft-recipe"
                    className="mb-1.5 block text-sm font-medium text-espresso"
                  >
                    Select Editable Recipe Draft
                  </label>
                  <select
                    id="target-draft-recipe"
                    value={selectedRecipeId}
                    onChange={(event) => setSelectedRecipeId(event.target.value)}
                    disabled={isUploading}
                    className="w-full rounded-xl border border-sand/50 bg-ivory/80 px-4 py-2.5 text-sm text-espresso focus:border-terracotta focus:outline-none"
                  >
                    {editableRecipes.map((draft) => (
                      <option key={draft.recipe_id} value={draft.recipe_id}>
                        {draft.title} ({draft.status})
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <div>
                  <label
                    htmlFor="recording-recipe-title"
                    className="mb-1.5 block text-sm font-medium text-espresso"
                  >
                    Recipe Title <span className="font-normal text-ink/55">(optional)</span>
                  </label>
                  <input
                    id="recording-recipe-title"
                    type="text"
                    value={recipeTitle}
                    onChange={(e) => setRecipeTitle(e.target.value)}
                    disabled={isUploading}
                    placeholder="e.g., Nani's Aam Ka Achar"
                    className="w-full rounded-xl border border-sand/50 bg-ivory/80 px-4 py-2.5 text-sm text-espresso placeholder:text-ink/45 focus:border-terracotta focus:outline-none"
                  />
                </div>
              )}

              <div>
                <p className="mb-2 text-sm font-medium text-espresso">Spoken Language</p>
                <div className="grid gap-2.5 sm:grid-cols-3">
                  {RECORDING_LANGUAGES.map((lang) => {
                    const isSelected = language === lang.value;
                    return (
                      <button
                        key={lang.value}
                        type="button"
                        onClick={() => setLanguage(lang.value)}
                        disabled={isUploading}
                        className={`rounded-xl border p-3 text-left transition-colors ${
                          isSelected
                            ? 'border-terracotta bg-terracotta/10 text-espresso'
                            : 'border-sand/45 bg-ivory/60 text-ink/75 hover:border-sand'
                        }`}
                      >
                        <p className="text-sm font-semibold">{lang.value}</p>
                        <p className="mt-0.5 text-xs text-ink/65">{lang.hint}</p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {contextError ? (
                <div
                  role="alert"
                  className="rounded-xl border border-terracotta/30 bg-terracotta/10 px-4 py-3 text-xs text-espresso"
                >
                  {contextError}
                </div>
              ) : null}

              <div className="border-t border-sand/30 pt-4">
                <Button
                  variant="primary"
                  onClick={() => void handleUploadAndSave()}
                  disabled={
                    !activeAudioFile ||
                    !activeFamily ||
                    contextLoading ||
                    isUploading ||
                    recorder.status === 'RECORDING' ||
                    recorder.status === 'PAUSED'
                  }
                  className="w-full sm:w-auto"
                >
                  {isUploading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Upload className="h-4 w-4" />
                  )}
                  {uploadPhase === 'creating_draft' && 'Creating Recipe Draft…'}
                  {uploadPhase === 'uploading' && `Uploading to S3 (${uploadPercent}%)…`}
                  {uploadPhase === 'confirming' && 'Confirming Upload…'}
                  {(uploadPhase === 'idle' ||
                    uploadPhase === 'error' ||
                    uploadPhase === 'confirmed') &&
                    (isS3Configured
                      ? 'Save Recording to Family Cookbook'
                      : 'Upload Recording (Requires AWS S3)')}
                </Button>

                {isUploading ? (
                  <div className="mt-3 space-y-1.5">
                    <div
                      role="progressbar"
                      aria-valuenow={uploadPercent}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      className="h-2 w-full overflow-hidden rounded-full bg-sand/30"
                    >
                      <div
                        className="h-full bg-terracotta transition-all"
                        style={{ width: `${uploadPercent}%` }}
                      />
                    </div>
                    <p className="text-xs text-ink/70">
                      {uploadPhase === 'creating_draft' && 'Preparing recipe draft…'}
                      {uploadPhase === 'uploading' && `Uploading encrypted audio (${uploadPercent}%)…`}
                      {uploadPhase === 'confirming' &&
                        'Verifying uploaded audio object and linking it to the recipe…'}
                    </p>
                  </div>
                ) : null}

                {uploadError ? (
                  <div
                    role="alert"
                    className="mt-4 flex items-start gap-2.5 rounded-xl border border-terracotta/40 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                    <div>
                      <p className="font-medium">Upload did not complete</p>
                      <p className="mt-0.5 text-xs text-ink/80">{uploadError}</p>
                    </div>
                  </div>
                ) : null}

                {uploadPhase === 'confirmed' && confirmedRecording ? (
                  <div
                    role="status"
                    className="mt-4 rounded-xl border border-sage/45 bg-sage/10 p-4 text-sm text-espresso"
                  >
                    <div className="flex items-start gap-2.5">
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                      <div className="w-full space-y-2">
                        <p className="font-semibold">
                          Recording saved and confirmed ({confirmedRecording.original_filename})
                        </p>
                        <p className="text-xs text-ink/75">
                          Your voice recording is securely stored and linked to the recipe. You can
                          generate a transcript with Amazon Transcribe below while keeping your
                          original audio intact (AI recipe structuring with Bedrock is reserved for
                          the next phase).
                        </p>
                        <AudioTranscriptionPanel
                          audioId={confirmedRecording.audio_id}
                          defaultSpokenLanguage={language}
                        />
                        {confirmedRecipeId ? (
                          <div className="flex flex-wrap gap-2 pt-2">
                            <Link to={`/recipes/${confirmedRecipeId}`}>
                              <Button variant="primary">
                                View Recipe &amp; Playback
                                <ArrowRight className="h-4 w-4" />
                              </Button>
                            </Link>
                            <Link to={`/recipes/${confirmedRecipeId}/edit`}>
                              <Button variant="outline">Open in Recipe Editor</Button>
                            </Link>
                          </div>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          </Card>
        </div>

        <aside className="space-y-6 lg:col-span-5">
          <Card>
            <h2 className="font-serif text-xl font-semibold text-espresso">
              How Preservation Works
            </h2>
            <ol className="mt-4 space-y-4 text-sm text-ink/80">
              <li className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-terracotta/15 text-xs font-semibold text-terracotta">
                  1
                </span>
                <div>
                  <p className="font-medium text-espresso">Capture the voice</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-ink/65">
                    Record directly with your device microphone or upload an existing family voice
                    memo in {language}.
                  </p>
                </div>
              </li>
              <li className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-terracotta/15 text-xs font-semibold text-terracotta">
                  2
                </span>
                <div>
                  <p className="font-medium text-espresso">Private family storage</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-ink/65">
                    Once S3 is configured, your audio uploads directly over a short-lived presigned
                    URL and is verified before linking to your recipe draft.
                  </p>
                </div>
              </li>
              <li className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-terracotta/15 text-xs font-semibold text-terracotta">
                  3
                </span>
                <div>
                  <p className="font-medium text-espresso">AI transcription (next phase)</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-ink/65">
                    Amazon Transcribe &amp; Bedrock will extract recipes in a future phase while
                    keeping vague phrases like “andaaz se” intact.
                  </p>
                </div>
              </li>
            </ol>
          </Card>

          <Card>
            <h3 className="font-serif text-lg font-semibold text-espresso">
              Active Recording Status
            </h3>
            <div className="mt-3 space-y-2 rounded-xl border border-sand/35 bg-ivory/75 p-4 text-xs text-ink/75">
              <div className="flex items-center justify-between">
                <span>Family kitchen</span>
                <span className="font-medium text-espresso">
                  {activeFamily?.family_name ?? (contextLoading ? 'Loading…' : 'Unavailable')}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span>Recorder state</span>
                <span className="font-medium text-espresso">{recorder.status}</span>
              </div>
              <div className="flex items-center justify-between">
                <span>Selected language</span>
                <span className="font-medium text-espresso">{language}</span>
              </div>
              <div className="flex items-center justify-between">
                <span>Cloud upload status</span>
                <span className="font-medium text-espresso">
                  {uploadPhase === 'confirmed'
                    ? 'Confirmed'
                    : isS3Configured
                      ? 'Ready for S3'
                      : 'Local preview only'}
                </span>
              </div>
            </div>
          </Card>
        </aside>
      </div>
    </div>
  );
}

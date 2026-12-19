import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Clock,
  Edit3,
  Globe,
  Loader2,
  Quote,
  RefreshCw,
  User as UserIcon,
  Users,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { AudioTranscriptionPanel } from '@/components/AudioTranscriptionPanel';
import { AndaazCalibrationPanel } from '@/components/AndaazCalibrationPanel';
import { MissingMemoryPanel } from '@/components/MissingMemoryPanel';
import { RecipeDebuggerPanel } from '@/components/RecipeDebuggerPanel';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { CertaintyBadge } from '@/components/CertaintyBadge';
import { RecipeNotFound } from '@/components/RecipeNotFound';
import { ApiError } from '@/services/api';
import { extractAudioIdFromReference } from '@/services/audioHelpers';
import { getAudioPlaybackUrl } from '@/services/audioService';
import { withDevSession } from '@/services/devAuth';
import { formatIngredientQuantityForDisplay } from '@/services/recipeHelpers';
import { getRecipe } from '@/services/recipeService';
import { ApiRecipe } from '@/types/api';

function formatPlaybackError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return 'Audio playback requires AWS S3 configuration on the backend.';
    }
    if (err.status === 409) {
      return 'This audio recording has not been confirmed yet and cannot be played.';
    }
    if (err.status === 403) {
      return 'You do not have permission to access this family audio recording.';
    }
    if (err.status === 404) {
      return 'The linked audio recording could not be found.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'Unable to load authorized audio playback link.';
}

export function RecipeDetailsPage() {
  const { recipeId } = useParams<{ recipeId: string }>();
  const [recipe, setRecipe] = useState<ApiRecipe | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [playbackUrl, setPlaybackUrl] = useState<string | null>(null);
  const [playbackLoading, setPlaybackLoading] = useState(false);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<
    'overview' | 'calibration' | 'memory' | 'debugger'
  >('overview');

  const loadRecipe = useCallback(async () => {
    if (!recipeId) {
      setNotFound(true);
      setLoading(false);
      return;
    }

    setLoading(true);
    setNotFound(false);
    setError(null);

    try {
      const data = await withDevSession(() => getRecipe(recipeId));
      setRecipe(data);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        setNotFound(true);
      } else {
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to load recipe details from the backend.'
        );
      }
      setRecipe(null);
    } finally {
      setLoading(false);
    }
  }, [recipeId]);

  useEffect(() => {
    void loadRecipe();
  }, [loadRecipe]);

  const audioId = extractAudioIdFromReference(recipe?.audio_reference);

  const loadAuthorizedPlayback = useCallback(async (targetAudioId: string) => {
    setPlaybackLoading(true);
    setPlaybackError(null);
    setPlaybackUrl(null);
    try {
      const response = await getAudioPlaybackUrl(targetAudioId);
      setPlaybackUrl(response.playback_url);
    } catch (err) {
      setPlaybackError(formatPlaybackError(err));
    } finally {
      setPlaybackLoading(false);
    }
  }, []);

  useEffect(() => {
    setPlaybackUrl(null);
    setPlaybackError(null);
    if (!audioId) {
      setPlaybackLoading(false);
      return;
    }
    let active = true;
    setPlaybackLoading(true);
    getAudioPlaybackUrl(audioId)
      .then((response) => {
        if (!active) return;
        setPlaybackUrl(response.playback_url);
      })
      .catch((err) => {
        if (!active) return;
        setPlaybackError(formatPlaybackError(err));
      })
      .finally(() => {
        if (!active) return;
        setPlaybackLoading(false);
      });
    return () => {
      active = false;
    };
  }, [audioId]);

  if (loading) {
    return (
      <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
        <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
        <span>Loading recipe details...</span>
      </Card>
    );
  }

  if (notFound) {
    return <RecipeNotFound recipeId={recipeId} />;
  }

  if (error || !recipe) {
    return (
      <Card className="mx-auto max-w-xl border-terracotta/40 py-8">
        <div className="flex items-start gap-3">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
          <div>
            <h1 className="font-serif text-xl font-semibold text-espresso">
              Could not load recipe
            </h1>
            <p className="mt-1 text-sm text-ink/75">
              {error ?? 'An unexpected error occurred while loading this recipe.'}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Button variant="primary" onClick={() => void loadRecipe()}>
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

  const sortedIngredients = [...recipe.ingredients].sort(
    (a, b) => a.display_order - b.display_order
  );
  const sortedInstructions = [...recipe.instructions].sort(
    (a, b) => a.step_number - b.step_number
  );
  const hasDirectAudioUrl = Boolean(
    recipe.audio_reference &&
      (recipe.audio_reference.startsWith('http://') ||
        recipe.audio_reference.startsWith('https://') ||
        recipe.audio_reference.startsWith('/'))
  );
  const activePlaybackSrc = playbackUrl ?? (hasDirectAudioUrl ? recipe.audio_reference : null);

  return (
    <div className="space-y-8">
      <div>
        <Link
          to="/cookbook"
          className="mb-4 inline-flex items-center gap-1.5 text-sm font-medium text-espresso/80 transition-colors hover:text-terracotta"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Cookbook
        </Link>

        <PageHeader
          title={recipe.title}
          subtitle={recipe.description ?? undefined}
          actions={
            <>
              <Link to="/cookbook">
                <Button variant="outline">Back to Cookbook</Button>
              </Link>
              <Link to={`/recipes/${recipe.recipe_id}/edit`}>
                <Button variant="primary">
                  <Edit3 className="h-4 w-4" />
                  Edit Recipe
                </Button>
              </Link>
            </>
          }
        />

        {/* Recipe Metadata Bar */}
        <div className="flex flex-wrap items-center gap-3 text-sm text-ink/80">
          {recipe.category ? (
            <span className="rounded-full border border-sand/50 bg-paper px-3.5 py-1 text-xs font-medium text-espresso">
              {recipe.category}
            </span>
          ) : null}
          <span className="rounded-full bg-sage-light px-3 py-1 text-xs font-medium text-sage">
            {recipe.status}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-sand/35 bg-paper px-3 py-1 text-xs text-espresso">
            <UserIcon className="h-3.5 w-3.5 text-terracotta" />
            Shared by {recipe.contributor_name ?? 'Family Member'}
          </span>
          {recipe.preparation_time ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sand/35 bg-paper px-3 py-1 text-xs text-espresso">
              <Clock className="h-3.5 w-3.5 text-sage" />
              {recipe.preparation_time}
            </span>
          ) : null}
          {recipe.servings ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sand/35 bg-paper px-3 py-1 text-xs text-espresso">
              <Users className="h-3.5 w-3.5 text-sage" />
              {recipe.servings} servings
            </span>
          ) : null}
          <span className="inline-flex items-center gap-1.5 rounded-full border border-sand/35 bg-paper px-3 py-1 text-xs text-espresso">
            <Globe className="h-3.5 w-3.5 text-terracotta" />
            {recipe.original_language}
          </span>
          {recipe.transfer_status && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                recipe.transfer_status === 'family_verified'
                  ? 'bg-emerald-100 text-emerald-800'
                  : recipe.transfer_status === 'recreated'
                    ? 'bg-amber-100 text-amber-900'
                    : 'bg-stone-200 text-stone-800'
              }`}
            >
              {recipe.transfer_status === 'family_verified'
                ? 'Family-Verified'
                : recipe.transfer_status === 'recreated'
                  ? 'Recreated'
                  : 'Preserved'}
            </span>
          )}
        </div>

        {/* Workflow Tabs */}
        <div
          role="tablist"
          aria-label="Recipe preservation tools"
          className="mt-5 flex flex-wrap gap-2 border-b border-sand/40 pb-3"
        >
          {(
            [
              ['overview', 'Recipe & Audio'],
              ['calibration', 'Andaaz Calibration'],
              ['memory', 'Missing Memory Detector'],
              ['debugger', 'Recipe Debugger'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={activeTab === key}
              onClick={() => setActiveTab(key)}
              className={`rounded-xl px-4 py-2 text-sm font-medium transition-colors ${
                activeTab === key
                  ? 'bg-terracotta text-white shadow-xs'
                  : 'bg-paper text-espresso hover:bg-sand/20'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {activeTab === 'calibration' && (
        <AndaazCalibrationPanel
          recipeId={recipe.recipe_id}
          recipeAudioRef={recipe.audio_reference}
        />
      )}

      {activeTab === 'memory' && <MissingMemoryPanel recipeId={recipe.recipe_id} />}

      {activeTab === 'debugger' && (
        <RecipeDebuggerPanel
          recipeId={recipe.recipe_id}
          onStatusChanged={() => void loadRecipe()}
        />
      )}

      {activeTab === 'overview' && (
        <>

      {/* Family Story & Original Audio Row */}
      <div className="grid gap-6 lg:grid-cols-12">
        {recipe.family_story ? (
          <Card className="lg:col-span-7">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-terracotta">
              <Quote className="h-4 w-4" />
              Family Story
            </div>
            <blockquote className="mt-3 font-serif text-lg italic leading-relaxed text-espresso">
              &ldquo;{recipe.family_story}&rdquo;
            </blockquote>
          </Card>
        ) : null}

        <Card className={recipe.family_story ? 'lg:col-span-5' : 'lg:col-span-12'}>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-espresso/75">
            {recipe.audio_reference ? (
              <Volume2 className="h-4 w-4 text-terracotta" />
            ) : (
              <VolumeX className="h-4 w-4 text-ink/50" />
            )}
            Original Voice Recording
          </div>

          {playbackLoading ? (
            <div className="mt-4 flex items-center gap-2 rounded-xl border border-sand/40 bg-ivory/70 p-4 text-sm text-ink/75">
              <Loader2 className="h-4 w-4 animate-spin text-terracotta" />
              <span>Requesting authorized audio playback link…</span>
            </div>
          ) : activePlaybackSrc ? (
            <div className="mt-4">
              <audio
                controls
                src={activePlaybackSrc}
                onError={() => {
                  setPlaybackUrl(null);
                  setPlaybackError(
                    'This temporary playback link expired or could not be played. Refresh to request a new authorized link.'
                  );
                }}
                className="w-full"
              >
                Your browser does not support the audio element.
              </audio>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-ink/65">
                <span>
                  Preserved in {recipe.original_language} by{' '}
                  {recipe.contributor_name ?? 'Family Member'}.
                </span>
                {audioId ? (
                  <button
                    type="button"
                    onClick={() => void loadAuthorizedPlayback(audioId)}
                    className="inline-flex items-center gap-1 font-medium text-terracotta hover:underline"
                  >
                    <RefreshCw className="h-3 w-3" />
                    Refresh link
                  </button>
                ) : null}
              </div>
            </div>
          ) : playbackError ? (
            <div
              role="alert"
              className="mt-3 rounded-xl border border-terracotta/35 bg-terracotta/10 p-4 text-sm text-espresso"
            >
              <p className="font-medium">Audio playback unavailable</p>
              <p className="mt-1 text-xs leading-relaxed text-ink/75">{playbackError}</p>
              {audioId ? (
                <div className="mt-3">
                  <Button
                    variant="outline"
                    onClick={() => void loadAuthorizedPlayback(audioId)}
                  >
                    <RefreshCw className="h-4 w-4" />
                    Refresh Playback Link
                  </Button>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="mt-3 rounded-xl border border-sand/40 bg-ivory/70 p-4 text-sm text-ink/75">
              <p className="font-medium text-espresso">Original audio not yet attached</p>
              <p className="mt-1 text-xs leading-relaxed text-ink/65">
                No confirmed audio recording is linked to this recipe yet. Real voice recordings
                recorded or uploaded for this recipe will play here.
              </p>
            </div>
          )}

          {audioId ? (
            <AudioTranscriptionPanel
              audioId={audioId}
              defaultSpokenLanguage={recipe.original_language}
              onTranscriptCompleted={(completedJob) => {
                if (completedJob.transcript_text !== null) {
                  setRecipe((prev) =>
                    prev
                      ? { ...prev, original_transcript: completedJob.transcript_text }
                      : prev
                  );
                }
              }}
            />
          ) : null}
        </Card>
      </div>

      {/* Ingredients & Instructions */}
      <div className="grid gap-8 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <div className="flex items-baseline justify-between border-b border-sand/30 pb-4">
            <h2 className="font-serif text-2xl font-semibold text-espresso">Ingredients</h2>
            <span className="text-xs text-ink/60">{sortedIngredients.length} items</span>
          </div>

          {sortedIngredients.length === 0 ? (
            <p className="mt-4 text-sm text-ink/70">
              No ingredients have been added to this recipe yet.
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-sand/25">
              {sortedIngredients.map((ingredient) => (
                <li key={ingredient.ingredient_id} className="py-3.5 first:pt-1 last:pb-1">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="font-medium text-espresso">{ingredient.name}</p>
                      {formatIngredientQuantityForDisplay(ingredient.quantity) ? (
                        <p className="mt-0.5 text-sm font-medium text-terracotta">
                          {ingredient.quantity}
                        </p>
                      ) : null}
                    </div>
                    <CertaintyBadge certainty={ingredient.certainty} />
                  </div>
                  {ingredient.original_phrase ? (
                    <p className="mt-1.5 text-xs italic text-ink/65">
                      Original phrase: &ldquo;{ingredient.original_phrase}&rdquo;
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-6 lg:col-span-7">
          <Card>
            <div className="flex items-baseline justify-between border-b border-sand/30 pb-4">
              <h2 className="font-serif text-2xl font-semibold text-espresso">
                Cooking Instructions
              </h2>
              <span className="text-xs text-ink/60">{sortedInstructions.length} steps</span>
            </div>

            {sortedInstructions.length === 0 ? (
              <p className="mt-4 text-sm text-ink/70">
                No cooking steps have been added yet.
              </p>
            ) : (
              <ol className="mt-5 space-y-5">
                {sortedInstructions.map((step) => (
                  <li key={step.instruction_id} className="flex gap-4">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-sand/60 bg-ivory font-serif text-sm font-semibold text-espresso">
                      {step.step_number}
                    </span>
                    <p className="pt-0.5 text-sm leading-relaxed text-ink/85 sm:text-base">
                      {step.instruction}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Card>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-sand/30 pb-3">
              <h2 className="font-serif text-xl font-semibold text-espresso">
                Original Transcript
              </h2>
              <span className="rounded-full bg-ivory px-3 py-1 text-xs font-medium text-espresso">
                {recipe.original_language}
              </span>
            </div>
            {recipe.original_transcript ? (
              <p className="mt-4 rounded-xl bg-ivory/75 p-4 text-sm italic leading-relaxed text-ink/85">
                &ldquo;{recipe.original_transcript}&rdquo;
              </p>
            ) : (
              <p className="mt-4 text-sm text-ink/70">
                No original transcript was entered for this recipe.
              </p>
            )}
          </Card>
        </div>
      </div>
        </>
      )}
    </div>
  );
}

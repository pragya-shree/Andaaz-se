import { useCallback, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  Info,
  Loader2,
  Plus,
  Save,
  Send,
  ShieldAlert,
  Trash2,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { CertaintyBadge } from '@/components/CertaintyBadge';
import { RecipeNotFound } from '@/components/RecipeNotFound';
import { ApiError } from '@/services/api';
import { extractAudioIdFromReference } from '@/services/audioHelpers';
import { getAudioExtraction } from '@/services/audioService';
import { withDevSession } from '@/services/devAuth';
import { getMyMembership, listFamilies } from '@/services/familyService';
import {
  createEmptyIngredient,
  renumberInstructions,
  STANDARD_RECIPE_CATEGORIES,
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
import {
  Ingredient,
  IngredientCertainty,
  RecipeInstruction,
  RecipeStatus,
} from '@/types';

const CERTAINTY_OPTIONS: IngredientCertainty[] = ['EXPLICIT', 'INFERRED', 'UNKNOWN'];
const LANGUAGE_OPTIONS = ['Hindi', 'English', 'Hinglish'] as const;

export function RecipeEditorPage() {
  const { recipeId } = useParams<{ recipeId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const isCreateMode = !recipeId;

  const [currentUser, setCurrentUser] = useState<ApiUser | null>(null);
  const [families, setFamilies] = useState<ApiFamily[]>([]);
  const [selectedFamilyId, setSelectedFamilyId] = useState('');
  const [existingRecipe, setExistingRecipe] = useState<ApiRecipe | null>(null);
  const [membership, setMembership] = useState<ApiFamilyMembership | null>(null);

  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState<string>(STANDARD_RECIPE_CATEGORIES[0]);
  const [preparationTime, setPreparationTime] = useState('');
  const [servings, setServings] = useState<string>('4');
  const [originalLanguage, setOriginalLanguage] = useState<string>('Hinglish');
  const [familyStory, setFamilyStory] = useState('');
  const [originalTranscript, setOriginalTranscript] = useState('');
  const [ingredients, setIngredients] = useState<Ingredient[]>([createEmptyIngredient()]);
  const [instructions, setInstructions] = useState<RecipeInstruction[]>([
    { stepNumber: 1, instruction: '' },
  ]);

  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [aiExtraction, setAiExtraction] = useState<RecipeExtractionJobResponse | null>(null);
  const [aiReviewConfirmed, setAiReviewConfirmed] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const applyRecipeToForm = useCallback((recipe: ApiRecipe) => {
    setExistingRecipe(recipe);
    setSelectedFamilyId(recipe.family_id);
    setTitle(recipe.title);
    setDescription(recipe.description ?? '');
    setCategory(recipe.category ?? STANDARD_RECIPE_CATEGORIES[0]);
    setPreparationTime(recipe.preparation_time ?? '');
    setServings(recipe.servings ? String(recipe.servings) : '');
    setOriginalLanguage(recipe.original_language || 'Hinglish');
    setFamilyStory(recipe.family_story ?? '');
    setOriginalTranscript(recipe.original_transcript ?? '');
    setIngredients(
      [...recipe.ingredients]
        .sort((a, b) => a.display_order - b.display_order)
        .map((item) => ({
          name: item.name,
          quantity: item.quantity,
          originalPhrase: item.original_phrase,
          certainty: item.certainty,
        }))
    );
    setInstructions(
      [...recipe.instructions]
        .sort((a, b) => a.step_number - b.step_number)
        .map((step) => ({
          stepNumber: step.step_number,
          instruction: step.instruction,
        }))
    );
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
          setMembership(null);
          setAiExtraction(null);
          setAiReviewConfirmed(false);
          setSelectedFamilyId(userFamilies[0]?.family_id ?? '');
          setTitle('');
          setDescription('');
          setCategory(STANDARD_RECIPE_CATEGORIES[0]);
          setPreparationTime('');
          setServings('4');
          setOriginalLanguage(session.user.preferred_language || 'Hinglish');
          setFamilyStory('');
          setOriginalTranscript('');
          setIngredients([createEmptyIngredient()]);
          setInstructions([{ stepNumber: 1, instruction: '' }]);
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

  const handleIngredientChange = <K extends keyof Ingredient>(
    index: number,
    field: K,
    value: Ingredient[K]
  ) => {
    setIngredients((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item))
    );
    setFeedback(null);
  };

  const handleAddIngredient = () => {
    setIngredients((prev) => [...prev, createEmptyIngredient()]);
    setFeedback(null);
  };

  const handleRemoveIngredient = (index: number) => {
    setIngredients((prev) => prev.filter((_, idx) => idx !== index));
    setFeedback(null);
  };

  const handleInstructionChange = (index: number, value: string) => {
    setInstructions((prev) =>
      prev.map((step, idx) => (idx === index ? { ...step, instruction: value } : step))
    );
    setFeedback(null);
  };

  const handleAddInstruction = () => {
    setInstructions((prev) =>
      renumberInstructions([...prev, { stepNumber: prev.length + 1, instruction: '' }])
    );
    setFeedback(null);
  };

  const handleRemoveInstruction = (index: number) => {
    setInstructions((prev) => renumberInstructions(prev.filter((_, idx) => idx !== index)));
    setFeedback(null);
  };

  const buildValidatedFormData = () => {
    const cleanedTitle = title.trim();
    if (!cleanedTitle) {
      throw new Error('Recipe title is required.');
    }

    const parsedServings = servings.trim() ? Number.parseInt(servings.trim(), 10) : null;
    if (
      parsedServings !== null &&
      (Number.isNaN(parsedServings) || parsedServings < 1 || parsedServings > 200)
    ) {
      throw new Error('Servings must be a number between 1 and 200.');
    }

    const nonEmptyIngredients = ingredients.filter(
      (item) => item.name.trim() || item.originalPhrase.trim()
    );
    for (let i = 0; i < nonEmptyIngredients.length; i += 1) {
      const ing = nonEmptyIngredients[i];
      if (!ing.name.trim() || !ing.quantity.trim() || !ing.originalPhrase.trim()) {
        throw new Error(
          `Ingredient ${i + 1} must include name, quantity (e.g., "andaaz se"), and original phrase.`
        );
      }
    }

    const nonEmptySteps = instructions.filter((step) => step.instruction.trim());
    const normalizedInstructions = renumberInstructions(
      nonEmptySteps.map((step) => ({
        stepNumber: step.stepNumber,
        instruction: step.instruction.trim(),
      }))
    );

    return {
      title: cleanedTitle,
      description: description.trim() || null,
      category: category.trim() || null,
      preparation_time: preparationTime.trim() || null,
      servings: parsedServings,
      original_language: originalLanguage.trim() || 'Hinglish',
      family_story: familyStory.trim() || null,
      original_transcript: originalTranscript.trim() || null,
      ingredients: nonEmptyIngredients.map((item, idx) => ({
        name: item.name.trim(),
        quantity: item.quantity.trim(),
        original_phrase: item.originalPhrase.trim(),
        certainty: item.certainty,
        display_order: idx,
      })),
      instructions: normalizedInstructions.map((step) => ({
        step_number: step.stepNumber,
        instruction: step.instruction,
      })),
    };
  };

  const handleSave = async () => {
    setFeedback(null);

    let formData: ReturnType<typeof buildValidatedFormData>;
    try {
      formData = buildValidatedFormData();
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Please check your recipe inputs.',
      });
      return;
    }

    setBusyAction('save');
    try {
      if (isCreateMode) {
        if (!selectedFamilyId) {
          throw new Error('Select a family space before saving a recipe draft.');
        }
        const created = await withDevSession(() =>
          createRecipe({
            family_id: selectedFamilyId,
            ...formData,
          })
        );
        navigate(`/recipes/${created.recipe_id}/edit`, {
          replace: true,
          state: {
            feedbackMessage: `Created recipe draft "${created.title}".`,
          },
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
      setBusyAction(null);
    }
  };

  const handleTransition = async (targetStatus: RecipeStatus) => {
    if (!existingRecipe) {
      return;
    }
    setFeedback(null);
    setBusyAction(`transition-${targetStatus}`);

    try {
      if (canEditFields && existingRecipe.status === 'DRAFT') {
        const { original_transcript: _ignored, ...updatePayload } = buildValidatedFormData();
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
  const uncertainIngredientCount = ingredients.filter(
    (item) => item.certainty === 'INFERRED' || item.certainty === 'UNKNOWN'
  ).length;
  const publishBlockedByAiReview = requiresHumanAiReview && !aiReviewConfirmed;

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
          title={isCreateMode ? 'New Recipe Draft' : 'Recipe Editor'}
          subtitle={
            isCreateMode
              ? 'Draft a traditional family recipe while preserving spoken expressions like "thoda sa" and "andaaz se".'
              : `Editing "${existingRecipe?.title ?? ''}" while keeping original transcript and phrases intact.`
          }
          actions={
            <>
              {existingRecipe ? (
                <Link to={`/recipes/${existingRecipe.recipe_id}`}>
                  <Button variant="outline">
                    <Eye className="h-4 w-4" />
                    View Details
                  </Button>
                </Link>
              ) : null}

              <Button
                variant="outline"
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
            Language: {originalLanguage}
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
          className={`flex items-start gap-3 rounded-2xl border px-4 py-3.5 text-sm ${
            feedback.type === 'error'
              ? 'border-terracotta/40 bg-terracotta/10 text-terracotta-dark'
              : 'border-sage/40 bg-sage-light text-espresso'
          }`}
        >
          {feedback.type === 'error' ? (
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          ) : (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
          )}
          <p>{feedback.message}</p>
        </div>
      ) : null}

      <div className="grid gap-8 lg:grid-cols-12">
        {/* Main Editable Form */}
        <div className="space-y-6 lg:col-span-8">
          <Card className="space-y-4">
            <h2 className="font-serif text-xl font-semibold text-espresso">Recipe Overview</h2>

            {isCreateMode && families.length > 1 ? (
              <div>
                <label
                  htmlFor="editor-family"
                  className="block text-sm font-medium text-espresso"
                >
                  Family space
                </label>
                <select
                  id="editor-family"
                  value={selectedFamilyId}
                  onChange={(e) => setSelectedFamilyId(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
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
              <label htmlFor="editor-title" className="block text-sm font-medium text-espresso">
                Recipe title
              </label>
              <input
                id="editor-title"
                type="text"
                disabled={!canEditFields}
                value={title}
                onChange={(e) => {
                  setTitle(e.target.value);
                  setFeedback(null);
                }}
                placeholder="e.g., Dadi's Slow-Simmered Kali Dal"
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
              />
            </div>

            <div>
              <label
                htmlFor="editor-description"
                className="block text-sm font-medium text-espresso"
              >
                Description
              </label>
              <textarea
                id="editor-description"
                rows={3}
                disabled={!canEditFields}
                value={description}
                onChange={(e) => {
                  setDescription(e.target.value);
                  setFeedback(null);
                }}
                placeholder="Short summary of the dish..."
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="editor-category"
                  className="block text-sm font-medium text-espresso"
                >
                  Category
                </label>
                <select
                  id="editor-category"
                  disabled={!canEditFields}
                  value={category}
                  onChange={(e) => {
                    setCategory(e.target.value);
                    setFeedback(null);
                  }}
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                >
                  {STANDARD_RECIPE_CATEGORIES.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="editor-language"
                  className="block text-sm font-medium text-espresso"
                >
                  Original language
                </label>
                <select
                  id="editor-language"
                  disabled={!canEditFields}
                  value={originalLanguage}
                  onChange={(e) => {
                    setOriginalLanguage(e.target.value);
                    setFeedback(null);
                  }}
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                >
                  {LANGUAGE_OPTIONS.map((lang) => (
                    <option key={lang} value={lang}>
                      {lang}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="editor-prep-time"
                  className="block text-sm font-medium text-espresso"
                >
                  Preparation time
                </label>
                <input
                  id="editor-prep-time"
                  type="text"
                  disabled={!canEditFields}
                  value={preparationTime}
                  onChange={(e) => {
                    setPreparationTime(e.target.value);
                    setFeedback(null);
                  }}
                  placeholder="e.g., 45 mins"
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                />
              </div>

              <div>
                <label
                  htmlFor="editor-servings"
                  className="block text-sm font-medium text-espresso"
                >
                  Servings
                </label>
                <input
                  id="editor-servings"
                  type="number"
                  min={1}
                  max={200}
                  disabled={!canEditFields}
                  value={servings}
                  onChange={(e) => {
                    setServings(e.target.value);
                    setFeedback(null);
                  }}
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                />
              </div>
            </div>

            <div>
              <label htmlFor="editor-story" className="block text-sm font-medium text-espresso">
                Family story
              </label>
              <textarea
                id="editor-story"
                rows={2}
                disabled={!canEditFields}
                value={familyStory}
                onChange={(e) => {
                  setFamilyStory(e.target.value);
                  setFeedback(null);
                }}
                placeholder="Where and when your family usually makes this dish..."
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
              />
            </div>
          </Card>

          {/* Editable Ingredients */}
          <Card className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sand/30 pb-4">
              <div>
                <h2 className="font-serif text-xl font-semibold text-espresso">Ingredients</h2>
                <p className="mt-0.5 text-xs text-ink/65">
                  Preserve natural expressions like &ldquo;thoda sa&rdquo;, &ldquo;andaaz se&rdquo;,
                  or &ldquo;as needed&rdquo; instead of inventing exact weights.
                </p>
              </div>
              {canEditFields ? (
                <Button variant="outline" onClick={handleAddIngredient}>
                  <Plus className="h-4 w-4" />
                  Add Ingredient
                </Button>
              ) : null}
            </div>

            {ingredients.length === 0 ? (
              <p className="rounded-xl bg-ivory/70 p-4 text-sm text-ink/70">
                No ingredients yet. Click &ldquo;Add Ingredient&rdquo; to add one.
              </p>
            ) : (
              <div className="space-y-4">
                {ingredients.map((ingredient, index) => (
                  <div
                    key={index}
                    className="space-y-3 rounded-2xl border border-sand/40 bg-ivory/50 p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold text-espresso">
                          Ingredient {index + 1}
                        </span>
                        <CertaintyBadge certainty={ingredient.certainty} />
                      </div>
                      {canEditFields ? (
                        <button
                          type="button"
                          onClick={() => handleRemoveIngredient(index)}
                          aria-label={`Remove ingredient ${index + 1}`}
                          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-terracotta hover:bg-terracotta/10"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Remove
                        </button>
                      ) : null}
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label
                          htmlFor={`ing-name-${index}`}
                          className="block text-xs font-medium text-espresso/80"
                        >
                          Ingredient name
                        </label>
                        <input
                          id={`ing-name-${index}`}
                          type="text"
                          disabled={!canEditFields}
                          value={ingredient.name}
                          onChange={(e) =>
                            handleIngredientChange(index, 'name', e.target.value)
                          }
                          placeholder="e.g., Cardamom Powder"
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor={`ing-qty-${index}`}
                          className="block text-xs font-medium text-espresso/80"
                        >
                          Quantity
                        </label>
                        <input
                          id={`ing-qty-${index}`}
                          type="text"
                          disabled={!canEditFields}
                          value={ingredient.quantity}
                          onChange={(e) =>
                            handleIngredientChange(index, 'quantity', e.target.value)
                          }
                          placeholder="e.g., thoda sa / andaaz se"
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor={`ing-phrase-${index}`}
                          className="block text-xs font-medium text-espresso/80"
                        >
                          Original phrase
                        </label>
                        <input
                          id={`ing-phrase-${index}`}
                          type="text"
                          disabled={!canEditFields}
                          value={ingredient.originalPhrase}
                          onChange={(e) =>
                            handleIngredientChange(index, 'originalPhrase', e.target.value)
                          }
                          placeholder="Exact phrase from recording"
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor={`ing-certainty-${index}`}
                          className="block text-xs font-medium text-espresso/80"
                        >
                          Certainty
                        </label>
                        <select
                          id={`ing-certainty-${index}`}
                          disabled={!canEditFields}
                          value={ingredient.certainty}
                          onChange={(e) =>
                            handleIngredientChange(
                              index,
                              'certainty',
                              e.target.value as IngredientCertainty
                            )
                          }
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                        >
                          {CERTAINTY_OPTIONS.map((option) => (
                            <option key={option} value={option}>
                              {option}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Editable Cooking Instructions */}
          <Card className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sand/30 pb-4">
              <h2 className="font-serif text-xl font-semibold text-espresso">
                Cooking Instructions
              </h2>
              {canEditFields ? (
                <Button variant="outline" onClick={handleAddInstruction}>
                  <Plus className="h-4 w-4" />
                  Add Step
                </Button>
              ) : null}
            </div>

            {instructions.length === 0 ? (
              <p className="rounded-xl bg-ivory/70 p-4 text-sm text-ink/70">
                No steps yet. Click &ldquo;Add Step&rdquo; to describe the cooking process.
              </p>
            ) : (
              <div className="space-y-3">
                {instructions.map((step, index) => (
                  <div
                    key={step.stepNumber}
                    className="flex items-start gap-3 rounded-2xl border border-sand/40 bg-ivory/50 p-3.5"
                  >
                    <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-sand/60 bg-paper font-serif text-sm font-semibold text-espresso">
                      {step.stepNumber}
                    </span>
                    <textarea
                      rows={2}
                      disabled={!canEditFields}
                      aria-label={`Step ${step.stepNumber}`}
                      value={step.instruction}
                      onChange={(e) => handleInstructionChange(index, e.target.value)}
                      placeholder="Describe this step clearly..."
                      className="min-w-0 flex-1 rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                    />
                    {canEditFields ? (
                      <button
                        type="button"
                        onClick={() => handleRemoveInstruction(index)}
                        aria-label={`Remove step ${step.stepNumber}`}
                        className="mt-1 rounded-lg p-2 text-terracotta hover:bg-terracotta/10"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Bottom Actions & Delete */}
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
                variant="outline"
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

        {/* Preserved Reference Panel */}
        <aside className="space-y-6 lg:col-span-4">
          <Card>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-espresso/75">
              <Info className="h-4 w-4 text-terracotta" />
              Original Transcript
            </div>
            <p className="mt-1 text-xs text-ink/60">
              {isCreateMode
                ? `Optional transcript note in ${originalLanguage}`
                : `Preserved reference in ${originalLanguage}`}
            </p>
            {isCreateMode ? (
              <textarea
                rows={5}
                aria-label="Original transcript"
                value={originalTranscript}
                onChange={(e) => setOriginalTranscript(e.target.value)}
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
                once audio storage is integrated.
              </p>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}

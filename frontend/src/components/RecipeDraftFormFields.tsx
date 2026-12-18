import { Plus, Trash2 } from 'lucide-react';
import { CertaintyBadge } from '@/components/CertaintyBadge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import {
  createEmptyIngredient,
  RecipeDraftFormState,
  renumberInstructions,
  STANDARD_RECIPE_CATEGORIES,
} from '@/services/recipeHelpers';
import { ApiFamily } from '@/types/api';
import { Ingredient, IngredientCertainty } from '@/types';

const CERTAINTY_OPTIONS: IngredientCertainty[] = ['EXPLICIT', 'INFERRED', 'UNKNOWN'];
const LANGUAGE_OPTIONS = ['Hindi', 'English', 'Hinglish'] as const;

interface RecipeDraftFormFieldsProps {
  form: RecipeDraftFormState;
  onChange: (updater: (prev: RecipeDraftFormState) => RecipeDraftFormState) => void;
  disabled?: boolean;
  families?: ApiFamily[];
  selectedFamilyId?: string;
  onFamilyChange?: (familyId: string) => void;
  showFamilySelector?: boolean;
  showLanguageSelect?: boolean;
  showTranscriptInput?: boolean;
  transcriptDisabledReason?: string;
}

export function RecipeDraftFormFields({
  form,
  onChange,
  disabled = false,
  families = [],
  selectedFamilyId = '',
  onFamilyChange,
  showFamilySelector = false,
  showLanguageSelect = true,
  showTranscriptInput = false,
  transcriptDisabledReason,
}: RecipeDraftFormFieldsProps) {
  const handleIngredientChange = <K extends keyof Ingredient>(
    index: number,
    field: K,
    value: Ingredient[K]
  ) => {
    onChange((prev) => ({
      ...prev,
      ingredients: prev.ingredients.map((item, idx) =>
        idx === index ? { ...item, [field]: value } : item
      ),
    }));
  };

  const handleAddIngredient = () => {
    onChange((prev) => ({
      ...prev,
      ingredients: [...prev.ingredients, createEmptyIngredient()],
    }));
  };

  const handleRemoveIngredient = (index: number) => {
    onChange((prev) => ({
      ...prev,
      ingredients: prev.ingredients.filter((_, idx) => idx !== index),
    }));
  };

  const handleInstructionChange = (index: number, value: string) => {
    onChange((prev) => ({
      ...prev,
      instructions: prev.instructions.map((step, idx) =>
        idx === index ? { ...step, instruction: value } : step
      ),
    }));
  };

  const handleAddInstruction = () => {
    onChange((prev) => ({
      ...prev,
      instructions: renumberInstructions([
        ...prev.instructions,
        { stepNumber: prev.instructions.length + 1, instruction: '' },
      ]),
    }));
  };

  const handleRemoveInstruction = (index: number) => {
    onChange((prev) => ({
      ...prev,
      instructions: renumberInstructions(
        prev.instructions.filter((_, idx) => idx !== index)
      ),
    }));
  };

  return (
    <div className="space-y-6">
      <Card className="space-y-4">
        <h2 className="font-serif text-xl font-semibold text-espresso">Recipe Overview</h2>

        {showFamilySelector && families.length > 1 && onFamilyChange ? (
          <div>
            <label htmlFor="editor-family" className="block text-sm font-medium text-espresso">
              Family space
            </label>
            <select
              id="editor-family"
              disabled={disabled}
              value={selectedFamilyId}
              onChange={(e) => onFamilyChange(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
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
            disabled={disabled}
            value={form.title}
            onChange={(e) =>
              onChange((prev) => ({ ...prev, title: e.target.value }))
            }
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
            disabled={disabled}
            value={form.description}
            onChange={(e) =>
              onChange((prev) => ({ ...prev, description: e.target.value }))
            }
            placeholder="Short summary of the dish..."
            className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
          />
        </div>

        <div className={`grid gap-4 ${showLanguageSelect ? 'sm:grid-cols-2' : ''}`}>
          <div>
            <label
              htmlFor="editor-category"
              className="block text-sm font-medium text-espresso"
            >
              Category
            </label>
            <select
              id="editor-category"
              disabled={disabled}
              value={form.category}
              onChange={(e) =>
                onChange((prev) => ({ ...prev, category: e.target.value }))
              }
              className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
            >
              <option value="">Not specified</option>
              {STANDARD_RECIPE_CATEGORIES.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </div>

          {showLanguageSelect ? (
            <div>
              <label
                htmlFor="editor-language"
                className="block text-sm font-medium text-espresso"
              >
                Original language
              </label>
              <select
                id="editor-language"
                disabled={disabled}
                value={form.originalLanguage}
                onChange={(e) =>
                  onChange((prev) => ({ ...prev, originalLanguage: e.target.value }))
                }
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
              >
                {LANGUAGE_OPTIONS.map((lang) => (
                  <option key={lang} value={lang}>
                    {lang}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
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
              disabled={disabled}
              value={form.preparationTime}
              onChange={(e) =>
                onChange((prev) => ({ ...prev, preparationTime: e.target.value }))
              }
              placeholder="e.g., 45 mins"
              className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
            />
          </div>

          <div>
            <label htmlFor="editor-servings" className="block text-sm font-medium text-espresso">
              Servings
            </label>
            <input
              id="editor-servings"
              type="number"
              min={1}
              max={200}
              disabled={disabled}
              value={form.servings}
              onChange={(e) =>
                onChange((prev) => ({ ...prev, servings: e.target.value }))
              }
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
            disabled={disabled}
            value={form.familyStory}
            onChange={(e) =>
              onChange((prev) => ({ ...prev, familyStory: e.target.value }))
            }
            placeholder="Where and when your family usually makes this dish..."
            className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
          />
        </div>

        {showTranscriptInput ? (
          <div>
            <label
              htmlFor="editor-transcript"
              className="block text-sm font-medium text-espresso"
            >
              Spoken notes / transcript{' '}
              <span className="font-normal text-ink/55">(optional)</span>
            </label>
            <textarea
              id="editor-transcript"
              rows={3}
              disabled={disabled || Boolean(transcriptDisabledReason)}
              value={form.originalTranscript}
              onChange={(e) =>
                onChange((prev) => ({ ...prev, originalTranscript: e.target.value }))
              }
              placeholder="Write down the spoken recipe notes in your family's own words..."
              className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
            />
            {transcriptDisabledReason ? (
              <p className="mt-1 text-xs text-ink/60">{transcriptDisabledReason}</p>
            ) : null}
          </div>
        ) : null}
      </Card>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sand/30 pb-4">
          <div>
            <h2 className="font-serif text-xl font-semibold text-espresso">Ingredients</h2>
            <p className="mt-0.5 text-xs text-ink/65">
              Preserve natural expressions like &ldquo;thoda sa&rdquo;, &ldquo;andaaz se&rdquo;,
              or &ldquo;as needed&rdquo; instead of inventing exact weights.
            </p>
          </div>
          {!disabled ? (
            <Button variant="outline" onClick={handleAddIngredient}>
              <Plus className="h-4 w-4" />
              Add Ingredient
            </Button>
          ) : null}
        </div>

        {form.ingredients.length === 0 ? (
          <p className="rounded-xl bg-ivory/70 p-4 text-sm text-ink/70">
            No ingredients yet. Click &ldquo;Add Ingredient&rdquo; to add one.
          </p>
        ) : (
          <div className="space-y-4">
            {form.ingredients.map((ingredient, index) => (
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
                  {!disabled ? (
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
                      disabled={disabled}
                      value={ingredient.name}
                      onChange={(e) => handleIngredientChange(index, 'name', e.target.value)}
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
                      disabled={disabled}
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
                      Original phrase{' '}
                      <span className="font-normal text-ink/55">(optional)</span>
                    </label>
                    <input
                      id={`ing-phrase-${index}`}
                      type="text"
                      disabled={disabled}
                      value={ingredient.originalPhrase}
                      onChange={(e) =>
                        handleIngredientChange(index, 'originalPhrase', e.target.value)
                      }
                      placeholder="Defaults to quantity + ingredient if blank"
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
                      disabled={disabled}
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

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sand/30 pb-4">
          <h2 className="font-serif text-xl font-semibold text-espresso">
            Cooking Instructions
          </h2>
          {!disabled ? (
            <Button variant="outline" onClick={handleAddInstruction}>
              <Plus className="h-4 w-4" />
              Add Step
            </Button>
          ) : null}
        </div>

        {form.instructions.length === 0 ? (
          <p className="rounded-xl bg-ivory/70 p-4 text-sm text-ink/70">
            No steps yet. Click &ldquo;Add Step&rdquo; to describe the cooking process.
          </p>
        ) : (
          <div className="space-y-3">
            {form.instructions.map((step, index) => (
              <div
                key={step.stepNumber}
                className="flex items-start gap-3 rounded-2xl border border-sand/40 bg-ivory/50 p-3.5"
              >
                <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-sand/60 bg-paper font-serif text-sm font-semibold text-espresso">
                  {step.stepNumber}
                </span>
                <textarea
                  rows={2}
                  disabled={disabled}
                  aria-label={`Step ${step.stepNumber}`}
                  value={step.instruction}
                  onChange={(e) => handleInstructionChange(index, e.target.value)}
                  placeholder="Describe this step clearly..."
                  className="min-w-0 flex-1 rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none disabled:opacity-65"
                />
                {!disabled ? (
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
    </div>
  );
}

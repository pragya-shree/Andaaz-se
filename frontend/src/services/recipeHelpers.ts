import {
  Ingredient,
  IngredientCertainty,
  Recipe,
  RecipeCategory,
  RecipeInstruction,
} from '@/types';
import { ApiRecipe, ApiRecipeCreatePayload } from '@/types/api';

export const STANDARD_RECIPE_CATEGORIES: RecipeCategory[] = [
  'Curries & Dal',
  'Breads & Rice',
  'Snacks & Chaat',
  'Sweets & Desserts',
  'Chutneys & Pickles',
  'Beverages',
];

export function mapApiRecipeToCardRecipe(apiRecipe: ApiRecipe): Recipe {
  return {
    id: apiRecipe.recipe_id,
    title: apiRecipe.title,
    description: apiRecipe.description ?? '',
    familyId: apiRecipe.family_id,
    contributorId: apiRecipe.contributor_id,
    contributorName: apiRecipe.contributor_name ?? 'Family Member',
    category: (apiRecipe.category as RecipeCategory) ?? 'Curries & Dal',
    preparationTime: apiRecipe.preparation_time ?? 'Time flexible',
    servings: apiRecipe.servings ?? 4,
    ingredients: apiRecipe.ingredients.map((item) => ({
      name: item.name,
      quantity: item.quantity,
      originalPhrase: item.original_phrase,
      certainty: item.certainty,
    })),
    instructions: apiRecipe.instructions.map((step) => ({
      stepNumber: step.step_number,
      instruction: step.instruction,
    })),
    originalLanguage: apiRecipe.original_language,
    originalTranscript: apiRecipe.original_transcript ?? '',
    audioUrl: apiRecipe.audio_reference ?? undefined,
    familyStory: apiRecipe.family_story ?? undefined,
    status: apiRecipe.status,
    createdAt: apiRecipe.created_at,
  };
}

export function formatRecordingTime(totalSeconds: number): string {
  const safeSeconds = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safeSeconds / 60);
  const seconds = safeSeconds % 60;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export const CERTAINTY_META: Record<
  IngredientCertainty,
  { label: string; description: string; badgeClass: string }
> = {
  EXPLICIT: {
    label: 'EXPLICIT',
    description: 'Stated directly in the recording',
    badgeClass: 'bg-sage-light text-sage border-sage/30',
  },
  INFERRED: {
    label: 'INFERRED',
    description: 'Mentioned in context; confirm measure',
    badgeClass: 'bg-sand/25 text-espresso border-sand/60',
  },
  UNKNOWN: {
    label: 'UNKNOWN',
    description: 'Needs family review before publishing',
    badgeClass: 'bg-terracotta/12 text-terracotta-dark border-terracotta/35',
  },
};

export const UNSPECIFIED_INGREDIENT_QUANTITY = 'Not specified';

const UNSPECIFIED_QUANTITY_VALUES = new Set([
  '',
  'not specified',
  'not specified in transcript',
  'inferred (not measured)',
]);

export function isUnspecifiedQuantity(quantity: string | null | undefined): boolean {
  if (!quantity) {
    return true;
  }
  return UNSPECIFIED_QUANTITY_VALUES.has(quantity.trim().toLowerCase());
}

export function formatIngredientQuantityForDisplay(
  quantity: string | null | undefined
): string | null {
  if (isUnspecifiedQuantity(quantity)) {
    return null;
  }
  return quantity!.trim();
}

export function createEmptyIngredient(): Ingredient {
  return {
    name: '',
    quantity: '',
    originalPhrase: '',
    certainty: 'UNKNOWN',
  };
}

export function renumberInstructions(
  instructions: RecipeInstruction[]
): RecipeInstruction[] {
  return instructions.map((item, index) => ({
    ...item,
    stepNumber: index + 1,
  }));
}

export interface RecipeDraftFormState {
  title: string;
  description: string;
  category: string;
  preparationTime: string;
  servings: string;
  originalLanguage: string;
  familyStory: string;
  originalTranscript: string;
  ingredients: Ingredient[];
  instructions: RecipeInstruction[];
}

export function createInitialDraftFormState(
  preferredLanguage = 'Hinglish'
): RecipeDraftFormState {
  return {
    title: '',
    description: '',
    category: '',
    preparationTime: '',
    servings: '',
    originalLanguage: preferredLanguage || 'Hinglish',
    familyStory: '',
    originalTranscript: '',
    ingredients: [createEmptyIngredient()],
    instructions: [{ stepNumber: 1, instruction: '' }],
  };
}

export function mapApiRecipeToDraftState(recipe: ApiRecipe): RecipeDraftFormState {
  const mappedIngredients = [...recipe.ingredients]
    .sort((a, b) => a.display_order - b.display_order)
    .map((item) => ({
      name: item.name,
      quantity: isUnspecifiedQuantity(item.quantity) ? '' : item.quantity,
      originalPhrase: item.original_phrase,
      certainty: item.certainty,
    }));

  const mappedInstructions = [...recipe.instructions]
    .sort((a, b) => a.step_number - b.step_number)
    .map((step) => ({
      stepNumber: step.step_number,
      instruction: step.instruction,
    }));

  return {
    title: recipe.title,
    description: recipe.description ?? '',
    category: recipe.category ?? '',
    preparationTime: recipe.preparation_time ?? '',
    servings: recipe.servings ? String(recipe.servings) : '',
    originalLanguage: recipe.original_language || 'Hinglish',
    familyStory: recipe.family_story ?? '',
    originalTranscript: recipe.original_transcript ?? '',
    ingredients: mappedIngredients,
    instructions: mappedInstructions,
  };
}

export function buildRecipeFormPayload(
  state: RecipeDraftFormState
): Omit<ApiRecipeCreatePayload, 'family_id'> {
  const cleanedTitle = state.title.trim();
  if (!cleanedTitle) {
    throw new Error('Please give your recipe a name before saving.');
  }

  const parsedServings = state.servings.trim()
    ? Number.parseInt(state.servings.trim(), 10)
    : null;
  if (
    parsedServings !== null &&
    (Number.isNaN(parsedServings) || parsedServings < 1 || parsedServings > 200)
  ) {
    throw new Error('Servings must be a number between 1 and 200.');
  }

  const nonEmptyIngredients = state.ingredients.filter((item) => {
    const hasName = Boolean(item.name.trim());
    const hasPhrase = Boolean(item.originalPhrase.trim());
    const qty = item.quantity.trim();
    return hasName || hasPhrase || Boolean(qty);
  });

  for (let i = 0; i < nonEmptyIngredients.length; i += 1) {
    const ing = nonEmptyIngredients[i];
    if (!ing.name.trim()) {
      throw new Error(`Please enter a name for ingredient ${i + 1} or remove it.`);
    }
  }

  const nonEmptySteps = state.instructions.filter((step) => step.instruction.trim());
  const normalizedInstructions = renumberInstructions(
    nonEmptySteps.map((step) => ({
      stepNumber: step.stepNumber,
      instruction: step.instruction.trim(),
    }))
  );

  return {
    title: cleanedTitle,
    description: state.description.trim() || null,
    category: state.category.trim() || null,
    preparation_time: state.preparationTime.trim() || null,
    servings: parsedServings,
    original_language: state.originalLanguage.trim() || 'Hinglish',
    family_story: state.familyStory.trim() || null,
    original_transcript: state.originalTranscript.trim() || null,
    ingredients: nonEmptyIngredients.map((item, idx) => {
      const cleanedName = item.name.trim();
      const rawQty = item.quantity.trim();
      const persistedQty = rawQty || UNSPECIFIED_INGREDIENT_QUANTITY;
      const cleanedPhrase =
        item.originalPhrase.trim() || (rawQty ? `${rawQty} ${cleanedName}` : cleanedName);
      return {
        name: cleanedName,
        quantity: persistedQty,
        original_phrase: cleanedPhrase,
        certainty: item.certainty,
        display_order: idx,
      };
    }),
    instructions: normalizedInstructions.map((step) => ({
      step_number: step.stepNumber,
      instruction: step.instruction,
    })),
  };
}

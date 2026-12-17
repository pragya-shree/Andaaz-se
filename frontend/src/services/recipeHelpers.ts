import {
  Ingredient,
  IngredientCertainty,
  Recipe,
  RecipeCategory,
  RecipeInstruction,
} from '@/types';
import { ApiRecipe } from '@/types/api';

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

export function createEmptyIngredient(): Ingredient {
  return {
    name: '',
    quantity: 'andaaz se',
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

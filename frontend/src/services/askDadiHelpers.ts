import { MOCK_FAMILY, MOCK_RECIPES } from '@/services/mockData';
import { Recipe } from '@/types';

export interface AskDadiReply {
  answer: string;
  referencedRecipes: Recipe[];
}

const STOP_WORDS = new Set([
  'a',
  'an',
  'and',
  'are',
  'behind',
  'can',
  'cook',
  'dadi',
  'do',
  'does',
  'for',
  'from',
  'have',
  'how',
  'i',
  'in',
  'is',
  'it',
  'make',
  'me',
  'my',
  'of',
  'on',
  'please',
  'recipe',
  'recipes',
  'show',
  'some',
  'story',
  'tell',
  'that',
  'the',
  'this',
  'to',
  'use',
  'using',
  'what',
  'which',
  'with',
]);

export function getInitials(name: string): string {
  const parts = name
    .replace(/\(.*?\)/g, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) {
    return 'AS';
  }
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function tokenizeQuery(query: string): string[] {
  return query
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((token) => token.length > 1 && !STOP_WORDS.has(token));
}

function scoreRecipeMatch(recipe: Recipe, tokens: string[], rawLower: string): number {
  let score = 0;

  const titleLower = recipe.title.toLowerCase();
  const descLower = recipe.description.toLowerCase();
  const categoryLower = recipe.category.toLowerCase();
  const contributorLower = recipe.contributorName.toLowerCase();
  const storyLower = (recipe.familyStory ?? '').toLowerCase();
  const transcriptLower = recipe.originalTranscript.toLowerCase();
  const ingredientText = recipe.ingredients
    .map((ing) => `${ing.name} ${ing.quantity} ${ing.originalPhrase}`.toLowerCase())
    .join(' ');

  if (rawLower.includes('andaaz se') && ingredientText.includes('andaaz se')) {
    score += 4;
  }
  if (rawLower.includes('thoda sa') && ingredientText.includes('thoda sa')) {
    score += 4;
  }

  for (const token of tokens) {
    if (titleLower.includes(token)) score += 5;
    if (ingredientText.includes(token)) score += 4;
    if (categoryLower.includes(token)) score += 3;
    if (descLower.includes(token) || storyLower.includes(token)) score += 2;
    if (transcriptLower.includes(token) || contributorLower.includes(token)) score += 1;
  }

  return score;
}

export function buildAskDadiDemoReply(question: string): AskDadiReply {
  const trimmed = question.trim();
  const rawLower = trimmed.toLowerCase();
  const tokens = tokenizeQuery(trimmed);

  const wantsStory =
    rawLower.includes('story') || rawLower.includes('memory') || rawLower.includes('history');

  const ranked = MOCK_RECIPES.map((recipe) => ({
    recipe,
    score: scoreRecipeMatch(recipe, tokens, rawLower),
  }))
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score);

  if (ranked.length === 0 && wantsStory) {
    const storyRecipes = MOCK_RECIPES.filter((r) => Boolean(r.familyStory)).slice(0, 2);
    const storySummary = storyRecipes
      .map((r) => `• ${r.title}: "${r.familyStory}"`)
      .join('\n');

    return {
      answer: `Here are two preserved family stories from ${MOCK_FAMILY.name}'s demo cookbook:\n\n${storySummary}\n\n(Demo response grounded only in your sample cookbook entries.)`,
      referencedRecipes: storyRecipes,
    };
  }

  if (ranked.length === 0) {
    return {
      answer: `I checked ${MOCK_FAMILY.name}'s demo cookbook, and I couldn't find a recipe or note matching "${trimmed}". In this frontend demo, I can only answer from the ${MOCK_RECIPES.length} sample family recipes currently saved in mock data.`,
      referencedRecipes: [],
    };
  }

  const topMatches = ranked.slice(0, 2).map((entry) => entry.recipe);
  const primary = topMatches[0];

  if (wantsStory) {
    const storyText = primary.familyStory
      ? `"${primary.familyStory}"`
      : `${primary.title} does not have a written family story note yet in this demo dataset.`;

    return {
      answer: `From ${primary.contributorName}'s entry for ${primary.title}:\n\n${storyText}\n\n(Demo response grounded only in ${MOCK_FAMILY.name}'s mock cookbook.)`,
      referencedRecipes: [primary],
    };
  }

  if (topMatches.length === 1) {
    const ingredientsPreview = primary.ingredients
      .map((ing) => `${ing.name} (${ing.quantity})`)
      .join(', ');
    const stepsPreview = primary.instructions
      .map((step) => `${step.stepNumber}. ${step.instruction}`)
      .join('\n');

    return {
      answer: `In your family cookbook, ${primary.title} (shared by ${primary.contributorName}, ${primary.preparationTime}, serves ${primary.servings}) uses:\n• Ingredients: ${ingredientsPreview}\n\nSteps from the recorded entry:\n${stepsPreview}\n\n(Demo response grounded only in ${MOCK_FAMILY.name}'s mock cookbook.)`,
      referencedRecipes: [primary],
    };
  }

  const listSummary = topMatches
    .map(
      (r) =>
        `• ${r.title} (${r.category}, ${r.preparationTime}) — shared by ${r.contributorName}: ${r.description}`
    )
    .join('\n');

  return {
    answer: `I found ${topMatches.length} matching recipes in ${MOCK_FAMILY.name}'s demo cookbook:\n\n${listSummary}\n\nOpen either recipe below to view exact preserved phrases and steps. (Demo response grounded only in mock data.)`,
    referencedRecipes: topMatches,
  };
}

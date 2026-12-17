export type RecipeStatus =
  | 'UPLOADING'
  | 'PROCESSING'
  | 'DRAFT'
  | 'APPROVED'
  | 'PUBLISHED'
  | 'FAILED';

export type RecipeCategory =
  | 'Curries & Dal'
  | 'Breads & Rice'
  | 'Snacks & Chaat'
  | 'Sweets & Desserts'
  | 'Chutneys & Pickles'
  | 'Beverages';

export type IngredientCertainty = 'EXPLICIT' | 'INFERRED' | 'UNKNOWN';

export type FamilyRole = 'OWNER' | 'MEMBER';

export interface User {
  id: string;
  name: string;
  email: string;
  preferredLanguage: string;
}

export interface Family {
  id: string;
  name: string;
  ownerId: string;
  createdAt: string;
}

export interface FamilyMember {
  id: string;
  familyId: string;
  userId: string;
  name: string;
  email: string;
  role: FamilyRole;
  relation: string;
  joinedAt: string;
}

export interface Ingredient {
  name: string;
  quantity: string;
  originalPhrase: string;
  certainty: IngredientCertainty;
}

export interface RecipeInstruction {
  stepNumber: number;
  instruction: string;
}

export interface Recipe {
  id: string;
  title: string;
  description: string;
  familyId: string;
  contributorId: string;
  contributorName: string;
  category: RecipeCategory;
  preparationTime: string;
  servings: number;
  ingredients: Ingredient[];
  instructions: RecipeInstruction[];
  originalLanguage: string;
  originalTranscript: string;
  audioUrl?: string;
  imageUrl?: string;
  familyStory?: string;
  status: RecipeStatus;
  createdAt: string;
}

export interface NavItem {
  label: string;
  to: string;
  description?: string;
}

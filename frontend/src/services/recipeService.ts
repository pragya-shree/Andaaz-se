import { apiClient, ApiRequestOptions } from '@/services/api';
import { RecipeStatus } from '@/types';
import {
  ApiRecipe,
  ApiRecipeCreatePayload,
  ApiRecipeListResponse,
  ApiRecipeTransitionPayload,
  ApiRecipeUpdatePayload,
} from '@/types/api';

export interface ListRecipesParams {
  family_id?: string;
  category?: string;
  status?: RecipeStatus;
  search?: string;
  limit?: number;
  offset?: number;
}

export function createRecipe(
  payload: ApiRecipeCreatePayload,
  options?: ApiRequestOptions
): Promise<ApiRecipe> {
  return apiClient.post<ApiRecipe>('/recipes', payload, options);
}

export function listRecipes(
  params: ListRecipesParams = {},
  options?: ApiRequestOptions
): Promise<ApiRecipeListResponse> {
  const query = new URLSearchParams();
  if (params.family_id) {
    query.set('family_id', params.family_id);
  }
  if (params.category) {
    query.set('category', params.category);
  }
  if (params.status) {
    query.set('status', params.status);
  }
  if (params.search && params.search.trim()) {
    query.set('search', params.search.trim());
  }
  if (params.limit !== undefined) {
    query.set('limit', String(params.limit));
  }
  if (params.offset !== undefined) {
    query.set('offset', String(params.offset));
  }

  const queryString = query.toString();
  const path = queryString ? `/recipes?${queryString}` : '/recipes';
  return apiClient.get<ApiRecipeListResponse>(path, options);
}

export function getRecipe(
  recipeId: string,
  options?: ApiRequestOptions
): Promise<ApiRecipe> {
  return apiClient.get<ApiRecipe>(`/recipes/${encodeURIComponent(recipeId)}`, options);
}

export function updateRecipe(
  recipeId: string,
  payload: ApiRecipeUpdatePayload,
  options?: ApiRequestOptions
): Promise<ApiRecipe> {
  return apiClient.patch<ApiRecipe>(
    `/recipes/${encodeURIComponent(recipeId)}`,
    payload,
    options
  );
}

export function transitionRecipeStatus(
  recipeId: string,
  payload: ApiRecipeTransitionPayload,
  options?: ApiRequestOptions
): Promise<ApiRecipe> {
  return apiClient.post<ApiRecipe>(
    `/recipes/${encodeURIComponent(recipeId)}/transition`,
    payload,
    options
  );
}

export function deleteRecipe(
  recipeId: string,
  options?: ApiRequestOptions
): Promise<void> {
  return apiClient.delete(`/recipes/${encodeURIComponent(recipeId)}`, options);
}

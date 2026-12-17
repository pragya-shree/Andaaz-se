import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/services/api';
import {
  createRecipe,
  deleteRecipe,
  getRecipe,
  listRecipes,
  transitionRecipeStatus,
  updateRecipe,
} from '@/services/recipeService';

describe('recipeService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls exact backend recipe endpoints and query parameters', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const patchSpy = vi.spyOn(apiClient, 'patch').mockResolvedValue({});
    const deleteSpy = vi.spyOn(apiClient, 'delete').mockResolvedValue(undefined);

    await createRecipe({
      family_id: 'fam-1',
      title: 'Kali Dal',
      ingredients: [
        {
          name: 'Salt',
          quantity: 'thoda sa',
          original_phrase: 'thoda sa namak',
          certainty: 'EXPLICIT',
          display_order: 0,
        },
      ],
      instructions: [{ step_number: 1, instruction: 'Simmer slowly.' }],
    });

    await listRecipes({
      family_id: 'fam-1',
      category: 'Curries & Dal',
      status: 'PUBLISHED',
      search: 'Kali',
      limit: 20,
      offset: 0,
    });

    await getRecipe('rec-1');
    await updateRecipe('rec-1', { title: 'Updated Kali Dal' });
    await transitionRecipeStatus('rec-1', { target_status: 'PUBLISHED' });
    await deleteRecipe('rec-1');

    expect(postSpy).toHaveBeenNthCalledWith(
      1,
      '/recipes',
      expect.objectContaining({ family_id: 'fam-1', title: 'Kali Dal' }),
      undefined
    );
    expect(getSpy).toHaveBeenNthCalledWith(
      1,
      '/recipes?family_id=fam-1&category=Curries+%26+Dal&status=PUBLISHED&search=Kali&limit=20&offset=0',
      undefined
    );
    expect(getSpy).toHaveBeenNthCalledWith(2, '/recipes/rec-1', undefined);
    expect(patchSpy).toHaveBeenCalledWith(
      '/recipes/rec-1',
      { title: 'Updated Kali Dal' },
      undefined
    );
    expect(postSpy).toHaveBeenNthCalledWith(
      2,
      '/recipes/rec-1/transition',
      { target_status: 'PUBLISHED' },
      undefined
    );
    expect(deleteSpy).toHaveBeenCalledWith('/recipes/rec-1', undefined);
  });
});

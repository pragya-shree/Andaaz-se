import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CookbookPage } from '@/pages/CookbookPage';
import { RecipeDetailsPage } from '@/pages/RecipeDetailsPage';
import { RecipeEditorPage } from '@/pages/RecipeEditorPage';
import { ApiError } from '@/services/api';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as recipeService from '@/services/recipeService';
import {
  ApiFamily,
  ApiFamilyMembership,
  ApiRecipe,
  DevBootstrapResponse,
} from '@/types/api';

vi.mock('@/services/devAuth', async () => {
  const actual = await vi.importActual<typeof import('@/services/devAuth')>(
    '@/services/devAuth'
  );
  return {
    ...actual,
    bootstrapDevSession: vi.fn(),
    withDevSession: vi.fn(
      async <T,>(
        action: (session: {
          user: DevBootstrapResponse['user'];
          families: DevBootstrapResponse['families'];
        }) => Promise<T>
      ) => action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    ),
  };
});

vi.mock('@/services/familyService', () => ({
  listFamilies: vi.fn(),
  getMyMembership: vi.fn(),
}));

vi.mock('@/services/recipeService', () => ({
  createRecipe: vi.fn(),
  listRecipes: vi.fn(),
  getRecipe: vi.fn(),
  updateRecipe: vi.fn(),
  transitionRecipeStatus: vi.fn(),
  deleteRecipe: vi.fn(),
}));

const MOCK_USER = {
  user_id: 'user-owner-1',
  name: 'Kamla Mehta (Dadi)',
  email: 'kamla.mehta@example.com',
  preferred_language: 'Hindi',
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:00:00Z',
};

const MOCK_FAMILY: ApiFamily = {
  family_id: 'fam-1',
  family_name: 'Mehta Parivaar Kitchen',
  require_owner_approval: true,
  owner_id: 'user-owner-1',
  created_at: '2026-12-17T00:00:00Z',
};

const MOCK_BOOT: DevBootstrapResponse = {
  user: MOCK_USER,
  families: [MOCK_FAMILY],
  auth_mode: 'development-header',
  dev_auth_header: 'X-Dev-User-Id',
};

const OWNER_MEMBERSHIP: ApiFamilyMembership = {
  membership_id: 'mem-1',
  family_id: 'fam-1',
  user_id: 'user-owner-1',
  role: 'OWNER',
  relation: 'Grandmother',
  joined_at: '2026-12-17T00:00:00Z',
};

const SAMPLE_RECIPE: ApiRecipe = {
  recipe_id: 'rec-1',
  family_id: 'fam-1',
  contributor_id: 'user-owner-1',
  contributor_name: 'Kamla Mehta (Dadi)',
  title: "Dadi's Kali Dal",
  description: 'Slow-simmered black urad dal.',
  category: 'Curries & Dal',
  preparation_time: '1 hr 15 mins',
  servings: 6,
  original_language: 'Hindi',
  original_transcript: 'Thoda sa namak aur andaaz se makkhan daalna.',
  audio_reference: null,
  family_story: 'Sunday favorite in Jaipur.',
  status: 'DRAFT',
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:00:00Z',
  ingredients: [
    {
      ingredient_id: 'ing-1',
      recipe_id: 'rec-1',
      name: 'Salt',
      quantity: 'thoda sa',
      original_phrase: 'thoda sa namak',
      certainty: 'EXPLICIT',
      display_order: 0,
    },
  ],
  instructions: [
    {
      instruction_id: 'step-1',
      recipe_id: 'rec-1',
      step_number: 1,
      instruction: 'Soak urad dal overnight.',
    },
  ],
};

describe('Connected Recipe Pages', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(OWNER_MEMBERSHIP);
  });

  it('CookbookPage renders backend recipes, filters via API, and does not show mock data on error', async () => {
    vi.mocked(recipeService.listRecipes)
      .mockResolvedValueOnce({
        items: [SAMPLE_RECIPE],
        total: 1,
        limit: 50,
        offset: 0,
      })
      .mockRejectedValueOnce(new ApiError('Server unavailable', 503));

    render(
      <MemoryRouter>
        <CookbookPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Dadi's Kali Dal")).toBeInTheDocument();
    expect(screen.queryByText('Monsoon Masala Chai with Fresh Adrak')).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Beverages' }));

    await waitFor(() => {
      expect(recipeService.listRecipes).toHaveBeenLastCalledWith(
        expect.objectContaining({
          family_id: 'fam-1',
          category: 'Beverages',
        }),
        expect.any(Object)
      );
    });

    expect(await screen.findByText('Unable to load My Cookbook')).toBeInTheDocument();
    expect(screen.getByText('Server unavailable')).toBeInTheDocument();
  });

  it('RecipeDetailsPage displays backend recipe with preserved phrases and handles 404', async () => {
    vi.mocked(recipeService.getRecipe)
      .mockResolvedValueOnce(SAMPLE_RECIPE)
      .mockRejectedValueOnce(new ApiError('Recipe not found.', 404));

    const { unmount } = render(
      <MemoryRouter initialEntries={['/recipes/rec-1']}>
        <Routes>
          <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Dadi's Kali Dal")).toBeInTheDocument();
    expect(screen.getByText('thoda sa')).toBeInTheDocument();
    expect(screen.getByText(/thoda sa namak/)).toBeInTheDocument();
    expect(screen.getByText('EXPLICIT')).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={['/recipes/unknown-id']}>
        <Routes>
          <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Recipe not found')).toBeInTheDocument();
  });

  it('RecipeEditorPage saves edits, surfaces lifecycle transition errors, and publishes', async () => {
    vi.mocked(recipeService.getRecipe).mockResolvedValue(SAMPLE_RECIPE);
    vi.mocked(recipeService.updateRecipe).mockResolvedValue({
      ...SAMPLE_RECIPE,
      title: "Dadi's Slow-Simmered Kali Dal",
    });
    vi.mocked(recipeService.transitionRecipeStatus)
      .mockRejectedValueOnce(
        new ApiError('Invalid recipe status transition.', 409)
      )
      .mockResolvedValueOnce({
        ...SAMPLE_RECIPE,
        title: "Dadi's Slow-Simmered Kali Dal",
        status: 'PUBLISHED',
      });

    render(
      <MemoryRouter initialEntries={['/recipes/rec-1/edit']}>
        <Routes>
          <Route path="/recipes/:recipeId/edit" element={<RecipeEditorPage />} />
        </Routes>
      </MemoryRouter>
    );

    const titleInput = await screen.findByLabelText('Recipe title');
    const user = userEvent.setup();
    await user.clear(titleInput);
    await user.type(titleInput, "Dadi's Slow-Simmered Kali Dal");

    await user.click(screen.getAllByRole('button', { name: 'Save Changes' })[0]);
    await waitFor(() => {
      expect(recipeService.updateRecipe).toHaveBeenCalledWith(
        'rec-1',
        expect.objectContaining({ title: "Dadi's Slow-Simmered Kali Dal" })
      );
    });
    expect(
      await screen.findByText('Saved changes to "Dadi\'s Slow-Simmered Kali Dal".')
    ).toBeInTheDocument();

    // First transition attempt surfaces backend error
    await user.click(screen.getAllByRole('button', { name: 'Publish' })[0]);
    expect(
      await screen.findByText('Invalid recipe status transition.')
    ).toBeInTheDocument();

    // Second transition attempt succeeds
    await user.click(screen.getAllByRole('button', { name: 'Publish' })[0]);
    expect(
      await screen.findByText('Recipe status updated to PUBLISHED.')
    ).toBeInTheDocument();
    expect(screen.getByText('Status: PUBLISHED')).toBeInTheDocument();
  });
});

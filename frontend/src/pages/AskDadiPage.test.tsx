import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AskDadiPage } from '@/pages/AskDadiPage';
import { ApiError } from '@/services/api';
import * as assistantService from '@/services/assistantService';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as recipeService from '@/services/recipeService';
import { ApiFamily, ApiRecipe, AskDadiResponse, DevBootstrapResponse } from '@/types/api';

vi.mock('@/services/devAuth', async () => {
  const actual = await vi.importActual<typeof import('@/services/devAuth')>(
    '@/services/devAuth'
  );
  return {
    ...actual,
    bootstrapDevSession: vi.fn(),
    withDevSession: vi.fn(),
  };
});

vi.mock('@/services/familyService', () => ({
  listFamilies: vi.fn(),
}));

vi.mock('@/services/recipeService', () => ({
  listRecipes: vi.fn(),
}));

vi.mock('@/services/assistantService', () => ({
  askDadiQuestion: vi.fn(),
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

const PUBLISHED_RECIPE: ApiRecipe = {
  recipe_id: 'rec-dal-1',
  family_id: 'fam-1',
  contributor_id: 'user-owner-1',
  contributor_name: 'Kamla Mehta (Dadi)',
  title: "Dadi's Kali Dal",
  description: 'Slow-simmered urad dal.',
  category: 'Curries & Dal',
  preparation_time: '1 hr 15 mins',
  servings: 6,
  original_language: 'Hindi',
  original_transcript: 'Andaaz se namak.',
  audio_reference: null,
  family_story: 'Sunday dinner in Jaipur.',
  status: 'PUBLISHED',
  created_at: '2026-12-17T00:00:00Z',
  updated_at: '2026-12-17T00:00:00Z',
  ingredients: [
    {
      ingredient_id: 'ing-1',
      recipe_id: 'rec-dal-1',
      name: 'Salt',
      quantity: 'andaaz se',
      original_phrase: 'andaaz se namak',
      certainty: 'INFERRED',
      display_order: 0,
    },
  ],
  instructions: [],
};

describe('AskDadiPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(devAuth.withDevSession).mockImplementation(async (action) =>
      action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    );
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(recipeService.listRecipes)
      .mockResolvedValueOnce({
        items: [PUBLISHED_RECIPE],
        total: 1,
        limit: 25,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [],
        total: 0,
        limit: 25,
        offset: 0,
      });
  });

  it('asks a question, shows loading, displays grounded answer and navigable recipe cards', async () => {
    const user = userEvent.setup();
    let resolveAnswer!: (value: AskDadiResponse) => void;
    vi.mocked(assistantService.askDadiQuestion).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveAnswer = resolve;
        })
    );

    render(
      <MemoryRouter initialEntries={['/ask-dadi']}>
        <Routes>
          <Route path="/ask-dadi" element={<AskDadiPage />} />
          <Route path="/recipes/:recipeId" element={<div>Recipe Details Target Route</div>} />
        </Routes>
      </MemoryRouter>
    );

    const suggestedBtn = await screen.findByRole('button', {
      name: /how do we make dadi's kali dal\?/i,
    });
    await user.click(suggestedBtn);

    expect(
      await screen.findByText(/searching your family cookbook and asking dadi/i)
    ).toBeInTheDocument();

    resolveAnswer({
      answer: 'Simmer urad dal slowly and season salt andaaz se.',
      grounded: true,
      fallback_used: false,
      referenced_recipes: [
        {
          recipe_id: 'rec-dal-1',
          family_id: 'fam-1',
          title: "Dadi's Kali Dal",
          category: 'Curries & Dal',
          preparation_time: '1 hr 15 mins',
          contributor_name: 'Kamla Mehta (Dadi)',
          original_language: 'Hindi',
          status: 'PUBLISHED',
        },
      ],
      source_excerpts: [
        {
          recipe_id: 'rec-dal-1',
          recipe_title: "Dadi's Kali Dal",
          excerpt: 'andaaz se namak',
        },
      ],
      model_id: 'anthropic.claude-3-5-sonnet-20241022-v2:0',
    });

    expect(
      await screen.findByText('Simmer urad dal slowly and season salt andaaz se.')
    ).toBeInTheDocument();
    expect(screen.getByText('Grounded in Family Cookbook')).toBeInTheDocument();
    expect(screen.getByText(/“andaaz se namak”/i)).toBeInTheDocument();

    const recipeCardLink = screen.getByRole('link', { name: /dadi's kali dal/i });
    expect(recipeCardLink).toHaveAttribute('href', '/recipes/rec-dal-1');
    await user.click(recipeCardLink);
    expect(await screen.findByText('Recipe Details Target Route')).toBeInTheDocument();
  });

  it('displays clear ungrounded fallback when no family recipe matches', async () => {
    const user = userEvent.setup();
    vi.mocked(assistantService.askDadiQuestion).mockResolvedValueOnce({
      answer:
        "I searched your family's approved and published cookbook recipes, and I couldn't find anything matching croissants.",
      grounded: false,
      fallback_used: true,
      referenced_recipes: [],
      source_excerpts: [],
      model_id: null,
    });

    render(
      <MemoryRouter>
        <AskDadiPage />
      </MemoryRouter>
    );

    const input = await screen.findByLabelText(/ask dadi a question/i);
    await user.type(input, 'How do I bake croissants?');
    await user.click(screen.getByRole('button', { name: /^ask$/i }));

    expect(await screen.findByText('No matching cookbook recipe')).toBeInTheDocument();
    expect(
      screen.getByText(/no supporting approved or published family recipe matched this question/i)
    ).toBeInTheDocument();
  });

  it('handles 503 error and supports retry cleanly', async () => {
    const user = userEvent.setup();
    vi.mocked(assistantService.askDadiQuestion)
      .mockRejectedValueOnce(new ApiError('Ask Dadi is temporarily unavailable.', 503))
      .mockResolvedValueOnce({
        answer: 'Dadi uses andaaz se namak in Kali Dal.',
        grounded: true,
        fallback_used: false,
        referenced_recipes: [
          {
            recipe_id: 'rec-dal-1',
            family_id: 'fam-1',
            title: "Dadi's Kali Dal",
            category: 'Curries & Dal',
            preparation_time: '1 hr 15 mins',
            contributor_name: 'Kamla Mehta (Dadi)',
            original_language: 'Hindi',
            status: 'PUBLISHED',
          },
        ],
        source_excerpts: [],
        model_id: 'gemini-3.8-flash',
        provider: 'strands-gemini',
      });

    render(
      <MemoryRouter>
        <AskDadiPage />
      </MemoryRouter>
    );

    const input = await screen.findByLabelText(/ask dadi a question/i);
    await user.type(input, 'How much salt in Kali Dal?');
    await user.click(screen.getByRole('button', { name: /^ask$/i }));

    expect(
      await screen.findByText(/ask dadi is temporarily unavailable/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /retry/i }));

    await waitFor(() => {
      expect(screen.getByText('Dadi uses andaaz se namak in Kali Dal.')).toBeInTheDocument();
    });
    expect(assistantService.askDadiQuestion).toHaveBeenCalledTimes(2);
  });

  it('shows friendly messages for quota (429) and timeout (504) errors', async () => {
    const user = userEvent.setup();
    vi.mocked(assistantService.askDadiQuestion)
      .mockRejectedValueOnce(new ApiError('', 429))
      .mockRejectedValueOnce(new ApiError('', 504));

    render(
      <MemoryRouter>
        <AskDadiPage />
      </MemoryRouter>
    );

    const input = await screen.findByLabelText(/ask dadi a question/i);
    await user.type(input, 'How much salt in Kali Dal?');
    await user.click(screen.getByRole('button', { name: /^ask$/i }));

    expect(
      await screen.findByText(/ask dadi has reached its usage limit/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /retry/i }));

    expect(
      await screen.findByText(/ask dadi took too long to answer/i)
    ).toBeInTheDocument();
  });
});

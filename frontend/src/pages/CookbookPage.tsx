import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  BookOpen,
  Loader2,
  Mic,
  PenSquare,
  RotateCcw,
  Search,
  X,
} from 'lucide-react';
import { PageHeader } from '@/components/ui/PageHeader';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { RecipeCard } from '@/components/RecipeCard';
import { withDevSession } from '@/services/devAuth';
import { listFamilies } from '@/services/familyService';
import {
  mapApiRecipeToCardRecipe,
  STANDARD_RECIPE_CATEGORIES,
} from '@/services/recipeHelpers';
import { listRecipes } from '@/services/recipeService';
import { ApiFamily, ApiRecipe } from '@/types/api';
import { RecipeCategory } from '@/types';

type SelectedCategory = 'ALL' | RecipeCategory;

export function CookbookPage() {
  const [families, setFamilies] = useState<ApiFamily[]>([]);
  const [selectedFamilyId, setSelectedFamilyId] = useState<string | null>(null);
  const [recipes, setRecipes] = useState<ApiRecipe[]>([]);
  const [totalCount, setTotalCount] = useState(0);

  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<SelectedCategory>('ALL');

  const [initializing, setInitializing] = useState(true);
  const [loadingRecipes, setLoadingRecipes] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 200);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const loadFamiliesList = useCallback(async () => {
    setInitializing(true);
    setError(null);

    try {
      await withDevSession(async () => {
        const userFamilies = await listFamilies();
        setFamilies(userFamilies);
        setSelectedFamilyId((prev) =>
          prev && userFamilies.some((f) => f.family_id === prev)
            ? prev
            : (userFamilies[0]?.family_id ?? null)
        );
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load family spaces from the backend.'
      );
      setFamilies([]);
      setSelectedFamilyId(null);
    } finally {
      setInitializing(false);
    }
  }, []);

  useEffect(() => {
    void loadFamiliesList();
  }, [loadFamiliesList]);

  const fetchCookbookRecipes = useCallback(
    async (familyId: string, category: SelectedCategory, search: string, signal?: AbortSignal) => {
      setLoadingRecipes(true);
      setError(null);

      try {
        const response = await withDevSession(() =>
          listRecipes(
            {
              family_id: familyId,
              category: category === 'ALL' ? undefined : category,
              search: search || undefined,
              limit: 50,
              offset: 0,
            },
            { signal }
          )
        );
        setRecipes(response.items);
        setTotalCount(response.total);
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        setRecipes([]);
        setTotalCount(0);
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to load recipes from the backend.'
        );
      } finally {
        if (!signal?.aborted) {
          setLoadingRecipes(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    if (initializing || !selectedFamilyId) {
      return;
    }
    const controller = new AbortController();
    void fetchCookbookRecipes(
      selectedFamilyId,
      selectedCategory,
      debouncedSearch,
      controller.signal
    );
    return () => controller.abort();
  }, [initializing, selectedFamilyId, selectedCategory, debouncedSearch, fetchCookbookRecipes]);

  const activeFamily = families.find((f) => f.family_id === selectedFamilyId) ?? null;
  const hasActiveFilters = searchInput.trim().length > 0 || selectedCategory !== 'ALL';

  const handleClearFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setSelectedCategory('ALL');
  };

  const handleRetry = () => {
    if (!selectedFamilyId) {
      void loadFamiliesList();
      return;
    }
    void fetchCookbookRecipes(selectedFamilyId, selectedCategory, debouncedSearch);
  };

  return (
    <div>
      <PageHeader
        title="My Cookbook"
        subtitle={
          activeFamily
            ? `Browse and search the shared family recipes of ${activeFamily.family_name}.`
            : 'Browse and search your shared family recipe collection.'
        }
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <Link to="/editor">
              <Button variant="outline">
                <PenSquare className="h-4 w-4" />
                New Recipe Draft
              </Button>
            </Link>
            <Link to="/record">
              <Button variant="primary">
                <Mic className="h-4 w-4" />
                Record a Family Recipe
              </Button>
            </Link>
          </div>
        }
      />

      {families.length > 1 ? (
        <div className="mb-6 max-w-xs">
          <label htmlFor="cookbook-family-select" className="block text-xs font-medium text-espresso">
            Family Space
          </label>
          <select
            id="cookbook-family-select"
            value={selectedFamilyId ?? ''}
            onChange={(e) => setSelectedFamilyId(e.target.value)}
            className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none"
          >
            {families.map((fam) => (
              <option key={fam.family_id} value={fam.family_id}>
                {fam.family_name}
              </option>
            ))}
          </select>
        </div>
      ) : null}

      {/* Search & Category Controls */}
      <section aria-label="Search and filter recipes" className="mb-8 space-y-4">
        <div className="relative max-w-xl">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink/45"
          />
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by recipe title..."
            aria-label="Search recipes by title"
            className="w-full rounded-xl border border-sand/60 bg-paper py-2.5 pl-10 pr-10 text-sm text-ink placeholder:text-ink/45 shadow-sm focus:border-terracotta focus:outline-none focus:ring-2 focus:ring-terracotta/20"
          />
          {searchInput ? (
            <button
              type="button"
              onClick={() => {
                setSearchInput('');
                setDebouncedSearch('');
              }}
              aria-label="Clear search query"
              className="absolute right-3 top-1/2 -translate-y-1/2 rounded-lg p-1 text-ink/50 hover:bg-ivory-dark hover:text-espresso"
            >
              <X className="h-4 w-4" />
            </button>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Category filters">
          <button
            type="button"
            aria-pressed={selectedCategory === 'ALL'}
            onClick={() => setSelectedCategory('ALL')}
            className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors sm:text-sm ${
              selectedCategory === 'ALL'
                ? 'bg-terracotta text-paper shadow-sm'
                : 'border border-sand/50 bg-paper text-espresso hover:bg-ivory-dark'
            }`}
          >
            All Categories
          </button>

          {STANDARD_RECIPE_CATEGORIES.map((category) => {
            const isSelected = selectedCategory === category;
            return (
              <button
                key={category}
                type="button"
                aria-pressed={isSelected}
                onClick={() => setSelectedCategory(category)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors sm:text-sm ${
                  isSelected
                    ? 'bg-terracotta text-paper shadow-sm'
                    : 'border border-sand/50 bg-paper text-espresso hover:bg-ivory-dark'
                }`}
              >
                {category}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-sand/30 pt-4 text-sm text-ink/75">
          <p aria-live="polite">
            {loadingRecipes || initializing ? (
              'Loading recipes...'
            ) : (
              <>
                Showing <span className="font-semibold text-espresso">{recipes.length}</span> of{' '}
                <span className="font-semibold text-espresso">{totalCount}</span>{' '}
                {totalCount === 1 ? 'recipe' : 'recipes'}
                {selectedCategory !== 'ALL' ? ` in ${selectedCategory}` : ''}
              </>
            )}
          </p>

          {hasActiveFilters ? (
            <Button variant="ghost" onClick={handleClearFilters} className="px-3 py-1.5 text-xs">
              <RotateCcw className="h-3.5 w-3.5" />
              Clear filters
            </Button>
          ) : null}
        </div>
      </section>

      {/* States: Loading / Error / No Family / Populated / Empty */}
      {initializing || loadingRecipes ? (
        <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
          <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
          <span>Fetching recipes from your family cookbook...</span>
        </Card>
      ) : error ? (
        <Card className="border-terracotta/40 py-8">
          <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
              <div>
                <h2 className="font-serif text-xl font-semibold text-espresso">
                  Unable to load My Cookbook
                </h2>
                <p className="mt-1 text-sm text-ink/75">{error}</p>
              </div>
            </div>
            <Button variant="primary" onClick={handleRetry}>
              Retry
            </Button>
          </div>
        </Card>
      ) : !activeFamily ? (
        <Card className="mx-auto max-w-xl py-10 text-center">
          <h2 className="font-serif text-2xl font-semibold text-espresso">
            No family space found
          </h2>
          <p className="mt-2 text-sm text-ink/75">
            Create or join a Family Circle before adding recipes to your cookbook.
          </p>
          <div className="mt-6">
            <Link to="/family">
              <Button variant="primary">Open Family Circle</Button>
            </Link>
          </div>
        </Card>
      ) : recipes.length > 0 ? (
        <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-3">
          {recipes.map((apiRecipe) => (
            <RecipeCard
              key={apiRecipe.recipe_id}
              recipe={mapApiRecipeToCardRecipe(apiRecipe)}
              categoryLabel={apiRecipe.category}
              prepTimeLabel={apiRecipe.preparation_time}
              servingsCount={apiRecipe.servings}
            />
          ))}
        </div>
      ) : (
        <Card className="mx-auto max-w-xl py-10 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-sand/50 bg-ivory text-terracotta">
            <BookOpen className="h-6 w-6" />
          </div>
          <h2 className="mt-4 font-serif text-2xl font-semibold text-espresso">
            {hasActiveFilters ? 'No matching recipes found' : 'Your family cookbook is empty'}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink/75">
            {hasActiveFilters ? (
              <>
                We couldn&apos;t find any dishes matching
                {debouncedSearch ? ` "${debouncedSearch}"` : ' your current filters'}
                {selectedCategory !== 'ALL' ? ` in ${selectedCategory}` : ''}. Try clearing your
                filters or add a new recipe.
              </>
            ) : (
              `Start preserving ${activeFamily.family_name}'s traditional dishes by writing a recipe draft or recording a voice note.`
            )}
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
            {hasActiveFilters ? (
              <Button variant="outline" onClick={handleClearFilters}>
                <RotateCcw className="h-4 w-4" />
                Clear filters
              </Button>
            ) : null}
            <Link to="/editor">
              <Button variant="primary">
                <PenSquare className="h-4 w-4" />
                New Recipe Draft
              </Button>
            </Link>
            <Link to="/record">
              <Button variant="outline">
                <Mic className="h-4 w-4" />
                Record a Family Recipe
              </Button>
            </Link>
          </div>
        </Card>
      )}
    </div>
  );
}

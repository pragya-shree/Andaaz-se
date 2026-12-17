import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  Clock,
  Loader2,
  Mic,
  PenSquare,
  Sparkles,
  User as UserIcon,
  Users,
  UtensilsCrossed,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { RecipeCard } from '@/components/RecipeCard';
import { withDevSession } from '@/services/devAuth';
import { listFamilies, listFamilyMembers } from '@/services/familyService';
import { mapApiRecipeToCardRecipe } from '@/services/recipeHelpers';
import { listRecipes } from '@/services/recipeService';
import { ApiFamily, ApiRecipe, ApiUser } from '@/types/api';

export function HomeDashboardPage() {
  const [user, setUser] = useState<ApiUser | null>(null);
  const [family, setFamily] = useState<ApiFamily | null>(null);
  const [memberCount, setMemberCount] = useState(0);
  const [recipes, setRecipes] = useState<ApiRecipe[]>([]);
  const [totalRecipes, setTotalRecipes] = useState(0);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      await withDevSession(async (session) => {
        setUser(session.user);
        const families = await listFamilies();
        const activeFamily = families[0] ?? null;
        setFamily(activeFamily);

        if (!activeFamily) {
          setMemberCount(0);
          setRecipes([]);
          setTotalRecipes(0);
          return;
        }

        const [members, recipePage] = await Promise.all([
          listFamilyMembers(activeFamily.family_id),
          listRecipes({ family_id: activeFamily.family_id, limit: 10, offset: 0 }),
        ]);

        setMemberCount(members.length);
        setRecipes(recipePage.items);
        setTotalRecipes(recipePage.total);
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load dashboard data from the Andaaz Se backend.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const firstName = user?.name.split(' ')[0] ?? 'Chef';
  const featuredRecipe =
    recipes.find((item) => item.status === 'PUBLISHED') ?? recipes[0] ?? null;
  const recentRecipes = recipes
    .filter((item) => item.recipe_id !== featuredRecipe?.recipe_id)
    .slice(0, 3);

  return (
    <div className="space-y-10">
      {/* Welcome & Quick Action */}
      <section className="rounded-3xl border border-sand/40 bg-paper p-6 shadow-card sm:p-8 lg:p-10">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-sage-light px-3 py-1 text-xs font-medium text-sage">
                <Sparkles className="h-3.5 w-3.5" />
                {family ? family.family_name : 'Family Kitchen'}
              </span>
              {family ? (
                <Link
                  to="/family"
                  className="inline-flex items-center gap-1.5 rounded-full border border-sand/50 bg-ivory px-3 py-1 text-xs font-medium text-espresso transition-colors hover:bg-ivory-dark"
                >
                  <Users className="h-3.5 w-3.5 text-terracotta" />
                  {memberCount} {memberCount === 1 ? 'family member' : 'family members'}
                </Link>
              ) : null}
            </div>

            <h1 className="mt-4 font-serif text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">
              Namaste, {firstName}
            </h1>
            <p className="mt-2.5 text-sm leading-relaxed text-ink/75 sm:text-base">
              Every spoken memory, pinch of spice, and &ldquo;andaaz se&rdquo; measure from your
              family kitchen—preserved warmly in one shared heirloom cookbook.
            </p>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row lg:shrink-0">
            <Link to="/record">
              <Button variant="primary" className="w-full px-5 py-3 text-sm sm:w-auto">
                <Mic className="h-4 w-4" />
                Record a Family Recipe
              </Button>
            </Link>
            <Link to="/editor">
              <Button variant="outline" className="w-full px-5 py-3 text-sm sm:w-auto">
                <PenSquare className="h-4 w-4" />
                New Recipe Draft
              </Button>
            </Link>
          </div>
        </div>
      </section>

      {loading ? (
        <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
          <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
          <span>Loading your family cookbook dashboard...</span>
        </Card>
      ) : error ? (
        <Card className="border-terracotta/40 py-8">
          <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
              <div>
                <h2 className="font-serif text-xl font-semibold text-espresso">
                  Could not load Home Dashboard
                </h2>
                <p className="mt-1 text-sm text-ink/75">{error}</p>
              </div>
            </div>
            <Button variant="primary" onClick={() => void loadDashboard()}>
              Try Again
            </Button>
          </div>
        </Card>
      ) : !family ? (
        <Card className="mx-auto max-w-xl py-10 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-sand/50 bg-ivory text-terracotta">
            <Users className="h-6 w-6" />
          </div>
          <h2 className="mt-4 font-serif text-2xl font-semibold text-espresso">
            Create or join a Family Circle first
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink/75">
            Your family space is where shared heirloom recipes live. Set up your Family Circle to
            start preserving dishes.
          </p>
          <div className="mt-6 flex justify-center">
            <Link to="/family">
              <Button variant="primary">Go to Family Circle</Button>
            </Link>
          </div>
        </Card>
      ) : recipes.length === 0 ? (
        <Card className="mx-auto max-w-xl py-10 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-sand/50 bg-ivory text-terracotta">
            <BookOpen className="h-6 w-6" />
          </div>
          <h2 className="mt-4 font-serif text-2xl font-semibold text-espresso">
            {family.family_name}&apos;s cookbook is waiting for its first recipe
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink/75">
            Add your first family recipe draft now or explore the voice recording studio.
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
            <Link to="/editor">
              <Button variant="primary">
                <PenSquare className="h-4 w-4" />
                Write First Recipe Draft
              </Button>
            </Link>
            <Link to="/cookbook">
              <Button variant="outline">
                <BookOpen className="h-4 w-4" />
                Open My Cookbook
              </Button>
            </Link>
          </div>
        </Card>
      ) : (
        <>
          {/* Featured Family Recipe */}
          {featuredRecipe ? (
            <section aria-labelledby="featured-recipe-heading">
              <div className="mb-4 flex items-center justify-between">
                <h2
                  id="featured-recipe-heading"
                  className="font-serif text-2xl font-semibold text-espresso"
                >
                  Featured Family Recipe
                </h2>
                <span className="text-xs font-medium uppercase tracking-wider text-ink/55">
                  {featuredRecipe.status === 'PUBLISHED' ? 'Heirloom Spotlight' : featuredRecipe.status}
                </span>
              </div>

              <Card className="overflow-hidden p-0">
                <div className="grid md:grid-cols-12">
                  <div className="relative flex min-h-56 items-center justify-center border-b border-sand/30 bg-ivory-dark md:col-span-5 md:min-h-72 md:border-b-0 md:border-r">
                    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
                      <div className="flex h-16 w-16 items-center justify-center rounded-full border border-sand/60 bg-paper text-terracotta shadow-sm">
                        <UtensilsCrossed className="h-7 w-7" />
                      </div>
                      <p className="mt-3 font-serif text-sm italic text-espresso/80">
                        Recorded in {featuredRecipe.original_language}
                      </p>
                      {featuredRecipe.category ? (
                        <p className="mt-1 text-xs text-ink/60">{featuredRecipe.category}</p>
                      ) : null}
                    </div>

                    {featuredRecipe.category ? (
                      <span className="absolute left-4 top-4 rounded-full border border-sand/40 bg-paper/95 px-3 py-1 text-xs font-medium text-espresso shadow-sm">
                        {featuredRecipe.category}
                      </span>
                    ) : null}
                  </div>

                  <div className="flex flex-col justify-between p-6 sm:p-8 md:col-span-7">
                    <div>
                      <h3 className="font-serif text-2xl font-semibold text-espresso sm:text-3xl">
                        {featuredRecipe.title}
                      </h3>
                      {featuredRecipe.description ? (
                        <p className="mt-3 text-sm leading-relaxed text-ink/80 sm:text-base">
                          {featuredRecipe.description}
                        </p>
                      ) : null}

                      {featuredRecipe.family_story ? (
                        <blockquote className="mt-4 border-l-2 border-sand pl-4 font-serif text-sm italic leading-relaxed text-espresso/80">
                          &ldquo;{featuredRecipe.family_story}&rdquo;
                        </blockquote>
                      ) : null}
                    </div>

                    <div className="mt-6 flex flex-col gap-4 border-t border-sand/30 pt-5 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-ink/75 sm:text-sm">
                        <span className="inline-flex items-center gap-1.5 font-medium text-espresso">
                          <UserIcon className="h-4 w-4 text-terracotta" />
                          {featuredRecipe.contributor_name ?? 'Family Member'}
                        </span>
                        {featuredRecipe.preparation_time ? (
                          <span className="inline-flex items-center gap-1.5">
                            <Clock className="h-4 w-4 text-sage" />
                            {featuredRecipe.preparation_time}
                          </span>
                        ) : null}
                      </div>

                      <Link to={`/recipes/${featuredRecipe.recipe_id}`} className="shrink-0">
                        <Button variant="primary" className="w-full sm:w-auto">
                          View Recipe Details
                          <ArrowRight className="h-4 w-4" />
                        </Button>
                      </Link>
                    </div>
                  </div>
                </div>
              </Card>
            </section>
          ) : null}

          {/* Recently Added Recipes */}
          <section aria-labelledby="recently-added-heading">
            <div className="mb-5 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <h2
                  id="recently-added-heading"
                  className="font-serif text-2xl font-semibold text-espresso"
                >
                  Recently Added
                </h2>
                <p className="mt-1 text-sm text-ink/70">
                  Latest dishes shared across {family.family_name}.
                </p>
              </div>
              <Link
                to="/cookbook"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-terracotta transition-colors hover:text-terracotta-dark"
              >
                View complete cookbook ({totalRecipes}{' '}
                {totalRecipes === 1 ? 'recipe' : 'recipes'})
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>

            {recentRecipes.length > 0 ? (
              <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-3">
                {recentRecipes.map((apiRecipe) => (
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
              <Card className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
                <p className="text-sm text-ink/75">
                  You have {totalRecipes} {totalRecipes === 1 ? 'recipe' : 'recipes'} in{' '}
                  {family.family_name}. Add more recipes to grow your family collection.
                </p>
                <Link to="/editor">
                  <Button variant="outline">
                    <PenSquare className="h-4 w-4" />
                    Add Another Recipe
                  </Button>
                </Link>
              </Card>
            )}
          </section>
        </>
      )}
    </div>
  );
}

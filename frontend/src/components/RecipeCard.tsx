import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Clock, User as UserIcon, Users, UtensilsCrossed } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Recipe } from '@/types';

interface RecipeCardProps {
  recipe: Recipe;
  categoryLabel?: string | null;
  prepTimeLabel?: string | null;
  servingsCount?: number | null;
}

export function RecipeCard({
  recipe,
  categoryLabel,
  prepTimeLabel,
  servingsCount,
}: RecipeCardProps) {
  const [imageError, setImageError] = useState(false);
  const showImage = Boolean(recipe.imageUrl) && !imageError;
  const resolvedCategory = categoryLabel !== undefined ? categoryLabel : recipe.category;
  const resolvedPrepTime = prepTimeLabel !== undefined ? prepTimeLabel : recipe.preparationTime;
  const resolvedServings = servingsCount !== undefined ? servingsCount : recipe.servings;

  return (
    <Link
      to={`/recipes/${recipe.id}`}
      className="group block rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2 focus-visible:ring-offset-ivory"
    >
      <Card className="flex h-full flex-col overflow-hidden p-0 transition-shadow duration-200 group-hover:shadow-soft">
        <div className="relative h-44 w-full overflow-hidden border-b border-sand/30 bg-ivory-dark">
          {showImage ? (
            <img
              src={recipe.imageUrl}
              alt={recipe.title}
              onError={() => setImageError(true)}
              className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
            />
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center bg-ivory-dark px-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full border border-sand/50 bg-paper text-terracotta shadow-sm">
                <UtensilsCrossed className="h-5 w-5" />
              </div>
              <span className="mt-2.5 font-serif text-xs italic tracking-wide text-espresso/75">
                {recipe.originalLanguage} Heirloom Recipe
              </span>
            </div>
          )}

          {resolvedCategory ? (
            <span className="absolute left-3.5 top-3.5 rounded-full border border-sand/40 bg-paper/95 px-3 py-1 text-xs font-medium text-espresso shadow-sm">
              {resolvedCategory}
            </span>
          ) : null}
        </div>

        <div className="flex flex-1 flex-col justify-between p-5">
          <div>
            <h3 className="font-serif text-xl font-semibold leading-snug text-espresso transition-colors group-hover:text-terracotta">
              {recipe.title}
            </h3>
            {recipe.description ? (
              <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-ink/75">
                {recipe.description}
              </p>
            ) : null}
          </div>

          <div className="mt-5 space-y-2.5 border-t border-sand/30 pt-4 text-xs text-ink/75">
            <div className="flex items-center gap-2 font-medium text-espresso/90">
              <UserIcon className="h-3.5 w-3.5 shrink-0 text-terracotta" />
              <span className="truncate">{recipe.contributorName}</span>
            </div>

            {resolvedPrepTime || resolvedServings ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                {resolvedPrepTime ? (
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5 text-sage" />
                    {resolvedPrepTime}
                  </span>
                ) : null}
                {resolvedServings ? (
                  <span className="inline-flex items-center gap-1.5">
                    <Users className="h-3.5 w-3.5 text-sage" />
                    {resolvedServings} servings
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      </Card>
    </Link>
  );
}

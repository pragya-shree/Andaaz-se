import { CERTAINTY_META } from '@/services/recipeHelpers';
import { IngredientCertainty } from '@/types';

interface CertaintyBadgeProps {
  certainty: IngredientCertainty;
  showTitle?: boolean;
}

export function CertaintyBadge({ certainty, showTitle = true }: CertaintyBadgeProps) {
  const meta = CERTAINTY_META[certainty];

  return (
    <span
      title={showTitle ? meta.description : undefined}
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${meta.badgeClass}`}
    >
      {meta.label}
    </span>
  );
}

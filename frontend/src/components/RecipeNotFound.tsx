import { Link } from 'react-router-dom';
import { ArrowLeft, BookOpen } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';

interface RecipeNotFoundProps {
  recipeId?: string;
}

export function RecipeNotFound({ recipeId }: RecipeNotFoundProps) {
  return (
    <Card className="mx-auto max-w-xl py-10 text-center">
      <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-sand/50 bg-ivory text-terracotta">
        <BookOpen className="h-6 w-6" />
      </div>
      <h1 className="mt-4 font-serif text-2xl font-semibold text-espresso">
        Recipe not found
      </h1>
      <p className="mt-2 text-sm leading-relaxed text-ink/75">
        We couldn&apos;t find a family recipe{recipeId ? ` matching "${recipeId}"` : ''} in this
        cookbook. It may have been moved or hasn&apos;t been added yet.
      </p>
      <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
        <Link to="/cookbook">
          <Button variant="primary">
            <ArrowLeft className="h-4 w-4" />
            Back to Cookbook
          </Button>
        </Link>
        <Link to="/">
          <Button variant="outline">Go to Home</Button>
        </Link>
      </div>
    </Card>
  );
}

import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Mic, PenSquare } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';

export function AddRecipePage() {
  return (
    <div className="mx-auto max-w-4xl space-y-8 pb-10">
      <div>
        <Link
          to="/cookbook"
          className="inline-flex items-center gap-2 rounded-xl px-2 py-1.5 text-base font-medium text-espresso transition-colors hover:text-terracotta"
        >
          <ArrowLeft className="h-5 w-5" />
          Back to Cookbook
        </Link>
      </div>

      <div className="space-y-3 text-center">
        <h1 className="font-serif text-3xl font-semibold text-espresso sm:text-4xl">
          How would you like to add your recipe?
        </h1>
        <p className="mx-auto max-w-2xl text-base leading-relaxed text-ink/80 sm:text-lg">
          Choose whichever feels easiest today. Both save your dish safely into your family cookbook.
        </p>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        {/* Option 1: TELL YOUR RECIPE */}
        <Card className="flex flex-col justify-between border-2 border-terracotta/40 bg-paper p-7 shadow-warm transition-colors hover:border-terracotta sm:p-8">
          <div className="space-y-5">
            <div className="flex items-center gap-3.5">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-terracotta text-paper shadow-sm">
                <Mic className="h-7 w-7" />
              </span>
              <div>
                <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
                  Voice Method
                </p>
                <h2 className="font-serif text-2xl font-semibold tracking-tight text-espresso">
                  TELL YOUR RECIPE
                </h2>
              </div>
            </div>

            <p className="text-lg leading-relaxed text-ink">
              Speak naturally. We&apos;ll help turn your words into a recipe.
            </p>

            <ul className="space-y-2 rounded-2xl bg-ivory/85 p-4 text-base text-espresso/90">
              <li>1. Choose Hindi, Hinglish, or English</li>
              <li>2. Record yourself explaining the dish</li>
              <li>3. Review, make any small edits, and save</li>
            </ul>
          </div>

          <div className="pt-6">
            <Link to="/record" className="block">
              <Button
                variant="primary"
                className="min-h-14 w-full rounded-2xl px-6 py-4 text-lg font-semibold"
              >
                Tell Your Recipe
                <ArrowRight className="h-5 w-5" />
              </Button>
            </Link>
          </div>
        </Card>

        {/* Option 2: WRITE YOUR RECIPE */}
        <Card className="flex flex-col justify-between border-2 border-sage/45 bg-ivory/60 p-7 shadow-warm transition-colors hover:border-sage sm:p-8">
          <div className="space-y-5">
            <div className="flex items-center gap-3.5">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-sage text-paper shadow-sm">
                <PenSquare className="h-7 w-7" />
              </span>
              <div>
                <p className="text-xs font-semibold uppercase tracking-widest text-sage">
                  Written Method
                </p>
                <h2 className="font-serif text-2xl font-semibold tracking-tight text-espresso">
                  WRITE YOUR RECIPE
                </h2>
              </div>
            </div>

            <p className="text-lg leading-relaxed text-ink">
              Add ingredients and cooking steps yourself. You can also record a special tip.
            </p>

            <ul className="space-y-2 rounded-2xl bg-paper/90 p-4 text-base text-espresso/90">
              <li>1. Type the recipe name and ingredients</li>
              <li>2. Add cooking steps one at a time</li>
              <li>3. Optionally record a short tip or story, then save</li>
            </ul>
          </div>

          <div className="pt-6">
            <Link to="/editor" className="block">
              <Button
                variant="outline"
                className="min-h-14 w-full rounded-2xl border-espresso/30 bg-paper px-6 py-4 text-lg font-semibold text-espresso hover:bg-ivory-dark"
              >
                Write Your Recipe
                <ArrowRight className="h-5 w-5" />
              </Button>
            </Link>
          </div>
        </Card>
      </div>
    </div>
  );
}

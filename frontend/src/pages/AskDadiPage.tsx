import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Clock,
  Globe,
  Info,
  Loader2,
  MessageCircleHeart,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  User as UserIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { PageHeader } from '@/components/ui/PageHeader';
import { ApiError } from '@/services/api';
import { askDadiQuestion } from '@/services/assistantService';
import { withDevSession } from '@/services/devAuth';
import { listFamilies } from '@/services/familyService';
import { listRecipes } from '@/services/recipeService';
import {
  ApiFamily,
  ApiRecipe,
  AskDadiHistoryMessage,
  AskDadiRecipeRef,
  AskDadiSourceExcerpt,
} from '@/types/api';

interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  grounded?: boolean;
  fallbackUsed?: boolean;
  referencedRecipes?: AskDadiRecipeRef[];
  sourceExcerpts?: AskDadiSourceExcerpt[];
}

function formatAssistantError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return (
        err.detail ||
        'Ask Dadi is not configured or temporarily unavailable right now. Please try again shortly.'
      );
    }
    if (err.status === 429) {
      return (
        err.detail ||
        'Ask Dadi has reached its usage limit for now. Please wait a little while and try again.'
      );
    }
    if (err.status === 504) {
      return (
        err.detail ||
        'Ask Dadi took too long to answer just now. Please try asking your question again.'
      );
    }
    if (err.status === 401) {
      return 'Your session expired. Please sign in again to continue asking Dadi.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'Unable to reach Ask Dadi right now. Please try again.';
}

function buildSuggestedQuestions(recipes: ApiRecipe[]): string[] {
  if (recipes.length === 0) {
    return [];
  }

  const prompts: string[] = [];
  const first = recipes[0];
  prompts.push(`How do we make ${first.title}?`);

  const withStory = recipes.find((r) => Boolean(r.family_story?.trim()));
  if (withStory) {
    prompts.push(`Tell me the family story behind ${withStory.title}.`);
  }

  const ingPromptRecipe =
    recipes.find((r) => r.ingredients.length > 0 && r.recipe_id !== first.recipe_id) ??
    recipes.find((r) => r.ingredients.length > 0);
  if (ingPromptRecipe && ingPromptRecipe.ingredients.length > 0) {
    prompts.push(
      `What ingredients go into ${ingPromptRecipe.title}, and which ones use andaaz se?`
    );
  }

  if (recipes.length > 1) {
    prompts.push(`Compare preparation notes across ${recipes[0].title} and ${recipes[1].title}.`);
  }

  return Array.from(new Set(prompts)).slice(0, 4);
}

export function AskDadiPage() {
  const [familyName, setFamilyName] = useState<string>('your family cookbook');
  const [approvedRecipes, setApprovedRecipes] = useState<ApiRecipe[]>([]);
  const [contextLoading, setContextLoading] = useState(true);
  const [contextError, setContextError] = useState<string | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputValue, setInputValue] = useState('');
  const [isResponding, setIsResponding] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [failedRetryPayload, setFailedRetryPayload] = useState<{
    question: string;
    history: AskDadiHistoryMessage[];
  } | null>(null);

  const loadCookbookContext = useCallback(async () => {
    setContextLoading(true);
    setContextError(null);
    try {
      const data = await withDevSession(async () => {
        const families: ApiFamily[] = await listFamilies();
        const primaryFamily = families[0] ?? null;
        if (!primaryFamily) {
          return { primaryFamily: null, visibleRecipes: [] as ApiRecipe[] };
        }
        const [publishedRes, approvedRes] = await Promise.all([
          listRecipes({ family_id: primaryFamily.family_id, status: 'PUBLISHED', limit: 25 }),
          listRecipes({ family_id: primaryFamily.family_id, status: 'APPROVED', limit: 25 }),
        ]);
        const merged = new Map<string, ApiRecipe>();
        for (const item of [...publishedRes.items, ...approvedRes.items]) {
          merged.set(item.recipe_id, item);
        }
        return {
          primaryFamily,
          visibleRecipes: Array.from(merged.values()),
        };
      });

      if (data.primaryFamily) {
        setFamilyName(data.primaryFamily.family_name);
      }
      setApprovedRecipes(data.visibleRecipes);
    } catch (err) {
      setContextError(
        err instanceof Error ? err.message : 'Unable to load your family cookbook context.'
      );
    } finally {
      setContextLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCookbookContext();
  }, [loadCookbookContext]);

  const suggestedQuestions = useMemo(
    () => buildSuggestedQuestions(approvedRecipes),
    [approvedRecipes]
  );

  const submitQuestion = async (
    rawQuestion: string,
    options: { appendUserMessage: boolean; historyOverride?: AskDadiHistoryMessage[] }
  ) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || isResponding) {
      return;
    }

    const historyForApi: AskDadiHistoryMessage[] =
      options.historyOverride ??
      messages.slice(-8).map((msg) => ({
        role: msg.sender,
        content: msg.text,
      }));

    if (options.appendUserMessage) {
      const userMsg: ChatMessage = {
        id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        sender: 'user',
        text: trimmed,
      };
      setMessages((prev) => [...prev, userMsg]);
      setInputValue('');
    }

    setIsResponding(true);
    setRequestError(null);
    setFailedRetryPayload(null);

    try {
      const response = await askDadiQuestion({
        question: trimmed,
        conversation_history: historyForApi,
      });

      const assistantMsg: ChatMessage = {
        id: `dadi-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        sender: 'assistant',
        text: response.answer,
        grounded: response.grounded,
        fallbackUsed: response.fallback_used,
        referencedRecipes: response.referenced_recipes,
        sourceExcerpts: response.source_excerpts,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setRequestError(formatAssistantError(err));
      setFailedRetryPayload({ question: trimmed, history: historyForApi });
    } finally {
      setIsResponding(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitQuestion(inputValue, { appendUserMessage: true });
  };

  const handleRetryLast = () => {
    if (!failedRetryPayload) {
      return;
    }
    void submitQuestion(failedRetryPayload.question, {
      appendUserMessage: false,
      historyOverride: failedRetryPayload.history,
    });
  };

  const handleResetChat = () => {
    setMessages([]);
    setRequestError(null);
    setFailedRetryPayload(null);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Ask Dadi"
        subtitle={`Explore approved and published recipes, kitchen memories, and traditional measures stored in ${familyName}.`}
        actions={
          messages.length > 0 ? (
            <Button variant="outline" onClick={handleResetChat} disabled={isResponding}>
              <RotateCcw className="h-4 w-4" />
              New Conversation
            </Button>
          ) : null
        }
      />

      <div
        role="note"
        className="flex items-start gap-3 rounded-2xl border border-sand/60 bg-paper px-4 py-3.5 text-sm text-espresso shadow-sm"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
        <p className="leading-relaxed">
          <span className="font-semibold">AI-Powered Family Recipe Assistant:</span> Ask Dadi
          reads only <code>APPROVED</code> and <code>PUBLISHED</code> recipes from your own family
          space and answers warmly without inventing missing ingredients, measurements, or
          memories. Unpublished drafts stay private.
        </p>
      </div>

      {contextError ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-2xl border border-terracotta/40 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
        >
          <span>{contextError}</span>
          <Button variant="outline" onClick={() => void loadCookbookContext()}>
            <RefreshCw className="h-4 w-4" />
            Retry
          </Button>
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Chat Column */}
        <Card className="flex min-h-[28rem] flex-col justify-between p-4 sm:p-6 lg:col-span-8">
          <div className="flex-1 space-y-5 overflow-y-auto pr-1">
            {messages.length === 0 ? (
              <div className="flex h-full min-h-64 flex-col items-center justify-center rounded-2xl border border-sand/35 bg-ivory/60 px-6 py-10 text-center">
                <div className="flex h-14 w-14 items-center justify-center rounded-full border border-sand/50 bg-paper text-terracotta shadow-sm">
                  <MessageCircleHeart className="h-6 w-6" />
                </div>
                <h2 className="mt-4 font-serif text-2xl font-semibold text-espresso">
                  Warm kitchen wisdom from {familyName}
                </h2>
                <p className="mt-2 max-w-md text-sm leading-relaxed text-ink/75">
                  {contextLoading
                    ? 'Loading your preserved family cookbook entries…'
                    : approvedRecipes.length > 0
                      ? `Ask about any of your ${approvedRecipes.length} approved or published recipes, approximate measures, or family stories.`
                      : 'No approved or published recipes are in your cookbook yet. Approve a draft in the Recipe Editor to make it searchable here.'}
                </p>
              </div>
            ) : (
              messages.map((msg) => {
                const isUser = msg.sender === 'user';
                const showUngroundedNotice = !isUser && (!msg.grounded || msg.fallbackUsed);

                return (
                  <div
                    key={msg.id}
                    className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[90%] space-y-3 rounded-2xl px-4 py-3.5 text-sm leading-relaxed sm:max-w-[82%] ${
                        isUser
                          ? 'bg-terracotta text-paper shadow-sm'
                          : 'border border-sand/45 bg-ivory/80 text-ink'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-semibold">
                        {isUser ? (
                          <span className="text-paper/90">You</span>
                        ) : (
                          <>
                            <span className="inline-flex items-center gap-2 text-espresso">
                              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-terracotta/15 text-terracotta">
                                <MessageCircleHeart className="h-3.5 w-3.5" />
                              </span>
                              Ask Dadi
                            </span>
                            {showUngroundedNotice ? (
                              <span className="rounded-full border border-sand/60 bg-sand/20 px-2 py-0.5 text-[11px] font-medium text-espresso">
                                No matching cookbook recipe
                              </span>
                            ) : (
                              <span className="rounded-full border border-sage/40 bg-sage/15 px-2 py-0.5 text-[11px] font-medium text-sage">
                                Grounded in Family Cookbook
                              </span>
                            )}
                          </>
                        )}
                      </div>

                      {showUngroundedNotice ? (
                        <div
                          role="note"
                          className="flex items-start gap-2 rounded-xl border border-sand/50 bg-paper px-3 py-2 text-xs text-espresso"
                        >
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-terracotta" />
                          <span>
                            No supporting approved or published family recipe matched this question.
                          </span>
                        </div>
                      ) : null}

                      <p className="whitespace-pre-line">{msg.text}</p>

                      {msg.sourceExcerpts && msg.sourceExcerpts.length > 0 ? (
                        <div className="space-y-1.5 rounded-xl border border-sand/35 bg-paper/75 p-3 text-xs">
                          <span className="block text-[11px] font-semibold uppercase tracking-wider text-ink/60">
                            Cookbook Excerpts
                          </span>
                          {msg.sourceExcerpts.map((item, idx) => (
                            <p key={`${item.recipe_id}-${idx}`} className="italic text-ink/80">
                              {item.recipe_title ? (
                                <strong className="not-italic text-espresso">
                                  {item.recipe_title}:{' '}
                                </strong>
                              ) : null}
                              &ldquo;{item.excerpt}&rdquo;
                            </p>
                          ))}
                        </div>
                      ) : null}

                      {msg.referencedRecipes && msg.referencedRecipes.length > 0 ? (
                        <div className="space-y-2 border-t border-sand/35 pt-3">
                          <span className="block text-[11px] font-semibold uppercase tracking-wider text-ink/60">
                            Referenced Family Recipes
                          </span>
                          <div className="grid gap-2 sm:grid-cols-2">
                            {msg.referencedRecipes.map((recipe) => (
                              <Link
                                key={recipe.recipe_id}
                                to={`/recipes/${recipe.recipe_id}`}
                                className="group block rounded-xl border border-sand/50 bg-paper p-3 transition-shadow hover:shadow-sm"
                              >
                                <p className="font-serif text-sm font-semibold text-espresso group-hover:text-terracotta">
                                  {recipe.title}
                                </p>
                                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-ink/65">
                                  <span className="inline-flex items-center gap-1">
                                    <UserIcon className="h-3 w-3 text-terracotta" />
                                    {recipe.contributor_name ?? 'Family Member'}
                                  </span>
                                  {recipe.preparation_time ? (
                                    <span className="inline-flex items-center gap-1">
                                      <Clock className="h-3 w-3 text-sage" />
                                      {recipe.preparation_time}
                                    </span>
                                  ) : null}
                                  <span className="inline-flex items-center gap-1">
                                    <Globe className="h-3 w-3 text-terracotta" />
                                    {recipe.original_language}
                                  </span>
                                </div>
                                <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-terracotta">
                                  View Recipe
                                  <ArrowRight className="h-3 w-3" />
                                </span>
                              </Link>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}

            {isResponding ? (
              <div className="flex justify-start" aria-live="polite">
                <div className="inline-flex items-center gap-2 rounded-2xl border border-sand/45 bg-ivory/80 px-4 py-2.5 text-xs font-medium text-espresso">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-terracotta" />
                  Searching your family cookbook and asking Dadi…
                </div>
              </div>
            ) : null}

            {requestError ? (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-terracotta/40 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
              >
                <div className="flex items-start gap-2.5">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                  <p className="text-xs leading-relaxed sm:text-sm">{requestError}</p>
                </div>
                {failedRetryPayload ? (
                  <Button
                    variant="outline"
                    onClick={handleRetryLast}
                    disabled={isResponding}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Retry
                  </Button>
                ) : null}
              </div>
            ) : null}
          </div>

          <form
            onSubmit={handleSubmit}
            className="mt-5 flex flex-col gap-2.5 border-t border-sand/30 pt-4 sm:flex-row"
          >
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              placeholder="Ask about a family recipe, ingredient, or story..."
              aria-label="Ask Dadi a question"
              disabled={isResponding}
              className="min-w-0 flex-1 rounded-xl border border-sand/60 bg-ivory/60 px-4 py-2.5 text-sm text-ink placeholder:text-ink/45 focus:border-terracotta focus:outline-none focus:ring-2 focus:ring-terracotta/20 disabled:opacity-65"
            />
            <Button
              type="submit"
              variant="primary"
              disabled={!inputValue.trim() || isResponding}
              className="shrink-0 px-5"
            >
              {isResponding ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              Ask
            </Button>
          </form>
        </Card>

        {/* Suggested Questions Sidebar */}
        <aside className="space-y-4 lg:col-span-4">
          <Card className="space-y-4">
            <h2 className="font-serif text-xl font-semibold text-espresso">
              Suggested Questions
            </h2>
            <p className="text-xs leading-relaxed text-ink/70">
              Prompts generated from {familyName}&apos;s approved and published recipes.
            </p>
            {suggestedQuestions.length > 0 ? (
              <div className="space-y-2.5">
                {suggestedQuestions.map((question) => (
                  <button
                    key={question}
                    type="button"
                    disabled={isResponding}
                    onClick={() =>
                      void submitQuestion(question, { appendUserMessage: true })
                    }
                    className="w-full rounded-xl border border-sand/50 bg-ivory/70 px-3.5 py-2.5 text-left text-sm font-medium text-espresso transition-colors hover:border-terracotta/50 hover:bg-ivory-dark disabled:opacity-50"
                  >
                    {question}
                  </button>
                ))}
              </div>
            ) : (
              <p className="rounded-xl border border-sand/40 bg-ivory/70 p-3 text-xs leading-relaxed text-ink/70">
                Approve or publish a recipe in your Cookbook to see tailored suggestions here. You
                can still ask a question at any time.
              </p>
            )}
          </Card>

          <Card>
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-terracotta" />
              <h3 className="font-serif text-base font-semibold text-espresso">
                Grounded in Your Family Cookbook
              </h3>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-ink/70">
              Ask Dadi preserves original expressions like &ldquo;thoda sa&rdquo; and
              &ldquo;andaaz se&rdquo;. When your family cookbook does not have an answer, Ask Dadi
              tells you honestly instead of guessing.
            </p>
          </Card>
        </aside>
      </div>
    </div>
  );
}

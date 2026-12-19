import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  HelpCircle,
  SearchCheck,
  XCircle,
} from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import {
  analyzeRecipeKnowledge,
  answerKnowledgeQuestion,
  declineKnowledgeQuestion,
  listKnowledgeQuestions,
} from '@/services/uspService';
import { ApiKnowledgeQuestion } from '@/types/api';

interface MissingMemoryPanelProps {
  recipeId: string;
}

export function MissingMemoryPanel({ recipeId }: MissingMemoryPanelProps) {
  const [questions, setQuestions] = useState<ApiKnowledgeQuestion[]>([]);
  const [suggestedCalibrations, setSuggestedCalibrations] = useState<string[]>([]);
  const [analysisSource, setAnalysisSource] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadQuestions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listKnowledgeQuestions(recipeId);
      setQuestions(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to load knowledge questions.'
      );
    } finally {
      setLoading(false);
    }
  }, [recipeId]);

  useEffect(() => {
    void loadQuestions();
  }, [loadQuestions]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      const res = await analyzeRecipeKnowledge(recipeId);
      setQuestions(res.questions);
      setSuggestedCalibrations(res.suggested_calibrations);
      setAnalysisSource(res.analysis_source);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to run Missing Memory Detector.'
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const handleAnswer = async (e: FormEvent, questionId: string) => {
    e.preventDefault();
    const text = (answers[questionId] || '').trim();
    if (!text) return;
    setBusyId(questionId);
    setError(null);
    try {
      await answerKnowledgeQuestion(questionId, { response_text: text });
      setAnswers((prev) => ({ ...prev, [questionId]: '' }));
      await loadQuestions();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save answer.');
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkUnknown = async (questionId: string) => {
    setBusyId(questionId);
    setError(null);
    try {
      await answerKnowledgeQuestion(questionId, { mark_unknown: true });
      await loadQuestions();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update question.');
    } finally {
      setBusyId(null);
    }
  };

  const handleDecline = async (questionId: string) => {
    setBusyId(questionId);
    setError(null);
    try {
      await declineKnowledgeQuestion(questionId);
      await loadQuestions();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to decline question.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <HelpCircle className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Missing Memory Detector
            </h2>
            <p className="text-sm text-stone-600">
              Finds unexplained phrases (“thoda sa”, “achha ho jaaye”) and asks targeted follow-up questions without repeating resolved ones.
            </p>
          </div>
        </div>
        <Button type="button" onClick={() => void handleAnalyze()} disabled={analyzing}>
          <SearchCheck className="mr-1.5 h-4 w-4" />
          {analyzing ? 'Analyzing Recipe...' : 'Detect Missing Knowledge'}
        </Button>
      </div>

      {analysisSource && (
        <p className="mb-3 text-xs text-stone-500">
          Analysis engine:{' '}
          <span className="font-medium">
            {analysisSource === 'bedrock'
              ? 'Amazon Bedrock'
              : 'Local Hinglish/English Heuristic Analyzer'}
          </span>
        </p>
      )}

      {suggestedCalibrations.length > 0 && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50/60 p-3 text-sm text-amber-950">
          <p className="font-medium">Suggested Personal Calibrations:</p>
          <ul className="mt-1 list-disc pl-5 text-xs">
            {suggestedCalibrations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mb-4 flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <p className="text-sm text-stone-500">Loading questions...</p>
      ) : questions.length === 0 ? (
        <p className="text-sm text-stone-500">
          No follow-up questions yet. Click “Detect Missing Knowledge” to scan this recipe for gaps.
        </p>
      ) : (
        <div className="space-y-4">
          {questions.map((q) => (
            <div
              key={q.question_id}
              className="rounded-xl border border-stone-200 bg-stone-50/70 p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <span className="inline-block rounded bg-amber-100 px-2 py-0.5 text-xs font-medium uppercase text-amber-900">
                    {q.knowledge_category}
                  </span>
                  <p className="mt-1.5 text-base font-medium text-stone-900">
                    {q.question}
                  </p>
                  {q.reason_for_question && (
                    <p className="mt-1 text-xs text-stone-600">
                      Why asked: {q.reason_for_question}
                    </p>
                  )}
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                    q.status === 'answered'
                      ? 'bg-emerald-100 text-emerald-800'
                      : q.status === 'pending'
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-stone-200 text-stone-700'
                  }`}
                >
                  {q.status}
                </span>
              </div>

              {q.status === 'answered' && q.response_text && (
                <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/70 p-3 text-sm text-emerald-950">
                  <div className="flex items-center gap-1.5 font-medium">
                    <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                    Contributor Clarification
                  </div>
                  <p className="mt-1">{q.response_text}</p>
                </div>
              )}

              {q.status === 'pending' && (
                <form
                  onSubmit={(e) => void handleAnswer(e, q.question_id)}
                  className="mt-3 space-y-2 border-t border-stone-200 pt-3"
                >
                  <textarea
                    rows={2}
                    value={answers[q.question_id] || ''}
                    onChange={(e) =>
                      setAnswers((prev) => ({
                        ...prev,
                        [q.question_id]: e.target.value,
                      }))
                    }
                    placeholder="Explain in Hindi, Hinglish, or English..."
                    className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button type="submit" disabled={busyId === q.question_id}>
                      Save Clarification
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={busyId === q.question_id}
                      onClick={() => void handleMarkUnknown(q.question_id)}
                    >
                      Not Sure / Unknown
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={busyId === q.question_id}
                      onClick={() => void handleDecline(q.question_id)}
                    >
                      <XCircle className="mr-1 h-3.5 w-3.5" />
                      Skip Question
                    </Button>
                  </div>
                </form>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

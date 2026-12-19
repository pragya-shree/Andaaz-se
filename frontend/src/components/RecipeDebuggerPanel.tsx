import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FlaskConical,
  GitBranch,
  Play,
  ThumbsDown,
  ThumbsUp,
  Volume2,
} from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import {
  createCookbackAttempt,
  createRecipeAdaptation,
  debugCookbackAttempt,
  listCookbackAttempts,
  listRecipeAdaptations,
  reviewCookbackAttempt,
} from '@/services/uspService';
import { extractAudioIdFromReference } from '@/services/audioHelpers';
import { getAudioPlaybackUrl } from '@/services/audioService';
import {
  ApiAdaptationRecord,
  ApiCookbackAttempt,
} from '@/types/api';

interface RecipeDebuggerPanelProps {
  recipeId: string;
  onStatusChanged?: () => void;
}

export function RecipeDebuggerPanel({
  recipeId,
  onStatusChanged,
}: RecipeDebuggerPanelProps) {
  const [attempts, setAttempts] = useState<ApiCookbackAttempt[]>([]);
  const [adaptations, setAdaptations] = useState<ApiAdaptationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Cookback form
  const [equipment, setEquipment] = useState('');
  const [quantitiesText, setQuantitiesText] = useState('');
  const [stepsText, setStepsText] = useState('');
  const [outcome, setOutcome] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [debuggingId, setDebuggingId] = useState<string | null>(null);
  const [reviewingId, setReviewingId] = useState<string | null>(null);

  // Supporting audio playback
  const [evidenceAudioUrls, setEvidenceAudioUrls] = useState<Record<string, string>>({});

  // Adaptation form
  const [sourceCtx, setSourceCtx] = useState('Gas stove / heavy-bottom kadhai');
  const [targetCtx, setTargetCtx] = useState('');
  const [adaptNotes, setAdaptNotes] = useState('');
  const [submittingAdapt, setSubmittingAdapt] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [att, adp] = await Promise.all([
        listCookbackAttempts(recipeId),
        listRecipeAdaptations(recipeId),
      ]);
      setAttempts(att);
      setAdaptations(adp);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to load cook-back history.'
      );
    } finally {
      setLoading(false);
    }
  }, [recipeId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateAttempt = async (e: FormEvent) => {
    e.preventDefault();
    if (!outcome.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const parsedQuantities: Record<string, string> = {};
      for (const line of quantitiesText.split('\n')) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        const [k, ...rest] = trimmed.split(':');
        if (k && rest.length > 0) {
          parsedQuantities[k.trim()] = rest.join(':').trim();
        } else {
          parsedQuantities[trimmed] = trimmed;
        }
      }
      const parsedSteps = stepsText
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean);

      await createCookbackAttempt(recipeId, {
        equipment_context: equipment.trim() || null,
        ingredients_used: Object.keys(parsedQuantities),
        actual_quantities: parsedQuantities,
        actual_steps: parsedSteps,
        observed_outcome: outcome.trim(),
        difficulty_notes: notes.trim() || null,
      });
      setEquipment('');
      setQuantitiesText('');
      setStepsText('');
      setOutcome('');
      setNotes('');
      await loadData();
      onStatusChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record attempt.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDebug = async (attemptId: string) => {
    setDebuggingId(attemptId);
    setError(null);
    try {
      await debugCookbackAttempt(attemptId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to debug attempt.');
    } finally {
      setDebuggingId(null);
    }
  };

  const handleReview = async (
    attemptId: string,
    review_status: 'approved' | 'rejected'
  ) => {
    setReviewingId(attemptId);
    setError(null);
    try {
      await reviewCookbackAttempt(attemptId, { review_status });
      await loadData();
      onStatusChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit review.');
    } finally {
      setReviewingId(null);
    }
  };

  const handlePlayEvidenceAudio = async (findingId: string, ref: string) => {
    const audioId = extractAudioIdFromReference(ref);
    if (!audioId) return;
    try {
      const res = await getAudioPlaybackUrl(audioId);
      setEvidenceAudioUrls((prev) => ({ ...prev, [findingId]: res.playback_url }));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to load supporting audio.'
      );
    }
  };

  const handleCreateAdaptation = async (e: FormEvent) => {
    e.preventDefault();
    if (!targetCtx.trim()) return;
    setSubmittingAdapt(true);
    setError(null);
    try {
      await createRecipeAdaptation(recipeId, {
        source_context: sourceCtx.trim(),
        target_context: targetCtx.trim(),
        adaptation_instructions: adaptNotes.trim() || null,
        use_ai: !adaptNotes.trim(),
      });
      setTargetCtx('');
      setAdaptNotes('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save adaptation.');
    } finally {
      setSubmittingAdapt(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Record Cookback Attempt */}
      <Card>
        <div className="mb-4 flex items-center gap-2">
          <FlaskConical className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Recipe Debugger & Cook-Back Log
            </h2>
            <p className="text-sm text-stone-600">
              Record how you cooked this dish. Compare your steps against family evidence and get a family review.
            </p>
          </div>
        </div>

        <form
          onSubmit={handleCreateAttempt}
          className="mb-6 grid gap-3 rounded-xl border border-stone-200 bg-stone-50/70 p-4 sm:grid-cols-2"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Equipment & Heat Source
            </label>
            <input
              type="text"
              value={equipment}
              onChange={(e) => setEquipment(e.target.value)}
              placeholder="e.g., Induction stove, thin steel pan"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Observed Outcome *
            </label>
            <input
              type="text"
              required
              value={outcome}
              onChange={(e) => setOutcome(e.target.value)}
              placeholder="e.g., Kheer turned sticky and thick at the bottom"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Actual Quantities Used (one per line, e.g., Rice: 1 cup)
            </label>
            <textarea
              rows={2}
              value={quantitiesText}
              onChange={(e) => setQuantitiesText(e.target.value)}
              placeholder="Rice: 1 handful&#10;Milk: 1 litre"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Actual Steps Followed (one per line)
            </label>
            <textarea
              rows={2}
              value={stepsText}
              onChange={(e) => setStepsText(e.target.value)}
              placeholder="Boiled milk on high flame&#10;Added dry rice directly"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Difficulty Notes (optional)
            </label>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Could not tell when the milk had reduced enough"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={submitting}>
              {submitting ? 'Recording...' : 'Record Cook-Back Attempt'}
            </Button>
          </div>
        </form>

        {loading ? (
          <p className="text-sm text-stone-500">Loading cook-back attempts...</p>
        ) : attempts.length === 0 ? (
          <p className="text-sm text-stone-500">
            No cook-back attempts recorded yet.
          </p>
        ) : (
          <div className="space-y-4">
            {attempts.map((att) => (
              <div
                key={att.attempt_id}
                className="rounded-xl border border-stone-200 bg-white p-4 shadow-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold text-stone-900">
                      {att.cook_name || 'Family Cook'} —{' '}
                      <span className="font-normal text-stone-700">
                        {att.observed_outcome}
                      </span>
                    </p>
                    {att.equipment_context && (
                      <p className="mt-0.5 text-xs text-stone-500">
                        Equipment: {att.equipment_context}
                      </p>
                    )}
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                      att.review_status === 'approved'
                        ? 'bg-emerald-100 text-emerald-800'
                        : att.review_status === 'rejected'
                          ? 'bg-rose-100 text-rose-800'
                          : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    Review: {att.review_status}
                  </span>
                </div>

                <div className="mt-3 flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={debuggingId === att.attempt_id}
                    onClick={() => void handleDebug(att.attempt_id)}
                  >
                    <Play className="mr-1.5 h-3.5 w-3.5" />
                    {debuggingId === att.attempt_id
                      ? 'Debugging...'
                      : 'Run Recipe Debugger'}
                  </Button>
                  {att.review_status === 'pending' && (
                    <>
                      <Button
                        type="button"
                        variant="secondary"
                        disabled={reviewingId === att.attempt_id}
                        onClick={() => void handleReview(att.attempt_id, 'approved')}
                      >
                        <ThumbsUp className="mr-1.5 h-3.5 w-3.5 text-emerald-700" />
                        Approve Recreation
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        disabled={reviewingId === att.attempt_id}
                        onClick={() => void handleReview(att.attempt_id, 'rejected')}
                      >
                        <ThumbsDown className="mr-1.5 h-3.5 w-3.5 text-rose-700" />
                        Needs Retry
                      </Button>
                    </>
                  )}
                </div>

                {att.debugging_summary && (
                  <div className="mt-4 space-y-3 rounded-xl border border-amber-200 bg-amber-50/40 p-3.5">
                    <p className="text-sm font-medium text-stone-900">
                      {att.debugging_summary}
                    </p>
                    {!att.has_sufficient_evidence && att.follow_up_questions.length > 0 && (
                      <div className="rounded-lg border border-amber-300 bg-amber-100/60 p-2.5 text-xs text-amber-950">
                        <p className="font-semibold">
                          More details needed before a confident diagnosis:
                        </p>
                        <ul className="mt-1 list-disc pl-4">
                          {att.follow_up_questions.map((q) => (
                            <li key={q}>{q}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {att.findings.map((f) => (
                      <div
                        key={f.finding_id}
                        className="rounded-lg border border-stone-200 bg-white p-3 text-sm"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-stone-900">
                            {f.deviation_type.replace(/_/g, ' ')}
                          </span>
                          <span
                            className={`rounded px-2 py-0.5 text-xs font-medium ${
                              f.evidence_level === 'family_confirmed'
                                ? 'bg-emerald-100 text-emerald-800'
                                : f.evidence_level === 'insufficient_evidence'
                                  ? 'bg-stone-200 text-stone-700'
                                  : 'bg-amber-100 text-amber-900'
                            }`}
                          >
                            {f.evidence_level.replace(/_/g, ' ')}
                          </span>
                        </div>
                        {f.expected_instruction && (
                          <p className="mt-1 text-xs text-stone-600">
                            <strong>Original:</strong> {f.expected_instruction}
                          </p>
                        )}
                        {f.reported_action && (
                          <p className="mt-0.5 text-xs text-stone-600">
                            <strong>Reported:</strong> {f.reported_action}
                          </p>
                        )}
                        <p className="mt-1.5 text-stone-800">{f.possible_explanation}</p>
                        {f.supporting_event_statement && (
                          <p className="mt-1 text-xs italic text-amber-900">
                            Family evidence: “{f.supporting_event_statement}”
                          </p>
                        )}
                        {f.supporting_event_audio_reference && (
                          <div className="mt-2">
                            {evidenceAudioUrls[f.finding_id] ? (
                              <audio
                                controls
                                src={evidenceAudioUrls[f.finding_id]}
                                className="w-full"
                              />
                            ) : (
                              <Button
                                type="button"
                                variant="secondary"
                                onClick={() =>
                                  void handlePlayEvidenceAudio(
                                    f.finding_id,
                                    f.supporting_event_audio_reference!
                                  )
                                }
                              >
                                <Volume2 className="mr-1.5 h-3.5 w-3.5" />
                                Play Family Correction Audio
                              </Button>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Context Adaptations */}
      <Card>
        <div className="mb-4 flex items-center gap-2">
          <GitBranch className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Kitchen Context Adaptations
            </h2>
            <p className="text-sm text-stone-600">
              Adapt for induction, pressure cooker, or smaller batches without altering the original family recipe.
            </p>
          </div>
        </div>

        <form onSubmit={handleCreateAdaptation} className="mb-4 grid gap-3 sm:grid-cols-2">
          <input
            type="text"
            required
            value={sourceCtx}
            onChange={(e) => setSourceCtx(e.target.value)}
            placeholder="Original context (e.g., Gas stove)"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
          />
          <input
            type="text"
            required
            value={targetCtx}
            onChange={(e) => setTargetCtx(e.target.value)}
            placeholder="Target context (e.g., Induction cooktop 600W)"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
          />
          <textarea
            rows={2}
            value={adaptNotes}
            onChange={(e) => setAdaptNotes(e.target.value)}
            placeholder="Adaptation notes (leave blank to generate an unverified AI draft)"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm sm:col-span-2"
          />
          <div className="sm:col-span-2">
            <Button type="submit" disabled={submittingAdapt}>
              {submittingAdapt ? 'Saving...' : 'Create Adaptation'}
            </Button>
          </div>
        </form>

        {adaptations.length > 0 && (
          <div className="space-y-2">
            {adaptations.map((a) => (
              <div
                key={a.adaptation_id}
                className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-stone-900">
                    {a.source_context} → {a.target_context}
                  </span>
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-900">
                    {a.verification_status === 'confirmed' ? (
                      <span className="inline-flex items-center gap-1">
                        <CheckCircle2 className="h-3 w-3" /> Tested
                      </span>
                    ) : (
                      `Unverified (${a.source_type.replace(/_/g, ' ')})`
                    )}
                  </span>
                </div>
                <p className="mt-1 text-stone-700">{a.adaptation_instructions}</p>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

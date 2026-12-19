import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Eye,
  Plus,
  Scale,
  Sparkles,
  AlertCircle,
} from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import {
  addCalibrationSample,
  createCalibration,
  createCookingEvent,
  createSensoryObservation,
  listCookingEvents,
  listRecipeCalibrations,
  listSensoryObservations,
  verifyCalibration,
} from '@/services/uspService';
import {
  ApiCalibration,
  ApiCookingEvent,
  ApiSensoryObservation,
  CookingEventType,
  SensoryType,
} from '@/types/api';

interface AndaazCalibrationPanelProps {
  recipeId: string;
  recipeAudioRef?: string | null;
}

export function AndaazCalibrationPanel({
  recipeId,
  recipeAudioRef,
}: AndaazCalibrationPanelProps) {
  const [calibrations, setCalibrations] = useState<ApiCalibration[]>([]);
  const [sensoryList, setSensoryList] = useState<ApiSensoryObservation[]>([]);
  const [events, setEvents] = useState<ApiCookingEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Add calibration form
  const [measurementName, setMeasurementName] = useState('');
  const [originalExpression, setOriginalExpression] = useState('');
  const [unit, setUnit] = useState('grams');
  const [initialValue, setInitialValue] = useState('');
  const [contextNote, setContextNote] = useState('');
  const [submittingCal, setSubmittingCal] = useState(false);

  // Add sample state
  const [sampleInputs, setSampleInputs] = useState<Record<string, string>>({});
  const [addingSampleId, setAddingSampleId] = useState<string | null>(null);

  // Sensory form
  const [sensoryType, setSensoryType] = useState<SensoryType>('aroma');
  const [sensoryExpr, setSensoryExpr] = useState('');
  const [sensoryExplain, setSensoryExplain] = useState('');
  const [submittingSensory, setSubmittingSensory] = useState(false);

  // Cooking event form
  const [eventType, setEventType] = useState<CookingEventType>('correction');
  const [eventDesc, setEventDesc] = useState('');
  const [eventQuote, setEventQuote] = useState('');
  const [submittingEvent, setSubmittingEvent] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cals, sens, evs] = await Promise.all([
        listRecipeCalibrations(recipeId),
        listSensoryObservations(recipeId),
        listCookingEvents(recipeId),
      ]);
      setCalibrations(cals);
      setSensoryList(sens);
      setEvents(evs);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to load calibration data.'
      );
    } finally {
      setLoading(false);
    }
  }, [recipeId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateCalibration = async (e: FormEvent) => {
    e.preventDefault();
    const numeric = Number(initialValue);
    if (!measurementName.trim() || !originalExpression.trim() || !numeric || numeric <= 0) {
      return;
    }
    setSubmittingCal(true);
    setError(null);
    try {
      await createCalibration(recipeId, {
        measurement_name: measurementName.trim(),
        original_expression: originalExpression.trim(),
        unit: unit.trim() || 'grams',
        initial_measurement: numeric,
        measurement_context: contextNote.trim() || null,
        evidence_reference: recipeAudioRef || null,
      });
      setMeasurementName('');
      setOriginalExpression('');
      setInitialValue('');
      setContextNote('');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save calibration.');
    } finally {
      setSubmittingCal(false);
    }
  };

  const handleAddSample = async (calibrationId: string) => {
    const raw = sampleInputs[calibrationId];
    const numeric = Number(raw);
    if (!numeric || numeric <= 0) return;
    setAddingSampleId(calibrationId);
    setError(null);
    try {
      await addCalibrationSample(calibrationId, { value: numeric });
      setSampleInputs((prev) => ({ ...prev, [calibrationId]: '' }));
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add sample.');
    } finally {
      setAddingSampleId(null);
    }
  };

  const handleVerify = async (calibrationId: string) => {
    setError(null);
    try {
      await verifyCalibration(calibrationId, 'confirmed');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to verify calibration.');
    }
  };

  const handleCreateSensory = async (e: FormEvent) => {
    e.preventDefault();
    if (!sensoryExpr.trim()) return;
    setSubmittingSensory(true);
    setError(null);
    try {
      await createSensoryObservation(recipeId, {
        sensory_type: sensoryType,
        original_expression: sensoryExpr.trim(),
        contributor_explanation: sensoryExplain.trim() || null,
        audio_reference: recipeAudioRef || null,
      });
      setSensoryExpr('');
      setSensoryExplain('');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save sensory cue.');
    } finally {
      setSubmittingSensory(false);
    }
  };

  const handleCreateEvent = async (e: FormEvent) => {
    e.preventDefault();
    if (!eventDesc.trim()) return;
    setSubmittingEvent(true);
    setError(null);
    try {
      await createCookingEvent(recipeId, {
        event_type: eventType,
        description: eventDesc.trim(),
        original_statement: eventQuote.trim() || null,
        audio_reference: recipeAudioRef || null,
      });
      setEventDesc('');
      setEventQuote('');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save cooking note.');
    } finally {
      setSubmittingEvent(false);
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

      {/* Personal Measurements */}
      <Card>
        <div className="mb-4 flex items-center gap-2">
          <Scale className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Andaaz Measurement Calibration
            </h2>
            <p className="text-sm text-stone-600">
              Measure how this cook actually holds a mutthi, chutki, or katori. Every sample is preserved without replacing the original phrase.
            </p>
          </div>
        </div>

        <form
          onSubmit={handleCreateCalibration}
          className="mb-6 grid gap-3 rounded-xl border border-stone-200 bg-stone-50/70 p-4 sm:grid-cols-2"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Measurement Name (e.g., Mutthi, Katori)
            </label>
            <input
              type="text"
              required
              value={measurementName}
              onChange={(e) => setMeasurementName(e.target.value)}
              placeholder="mutthi"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Original Spoken Phrase
            </label>
            <input
              type="text"
              required
              value={originalExpression}
              onChange={(e) => setOriginalExpression(e.target.value)}
              placeholder="Ek mutthi chawal"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              First Observed Sample
            </label>
            <input
              type="number"
              step="0.1"
              min="0.1"
              required
              value={initialValue}
              onChange={(e) => setInitialValue(e.target.value)}
              placeholder="42"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Unit
            </label>
            <select
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-sm"
            >
              <option value="grams">grams</option>
              <option value="ml">ml</option>
              <option value="tsp">tsp</option>
              <option value="tbsp">tbsp</option>
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-medium text-stone-700">
              Context Note (optional)
            </label>
            <input
              type="text"
              value={contextNote}
              onChange={(e) => setContextNote(e.target.value)}
              placeholder="Dadi's right-hand handful of basmati rice"
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={submittingCal} className="w-full sm:w-auto">
              <Plus className="mr-1.5 h-4 w-4" />
              {submittingCal ? 'Saving...' : 'Record Measurement'}
            </Button>
          </div>
        </form>

        {loading ? (
          <p className="text-sm text-stone-500">Loading calibrations...</p>
        ) : calibrations.length === 0 ? (
          <p className="text-sm text-stone-500">
            No personal measurements calibrated yet for this recipe.
          </p>
        ) : (
          <div className="space-y-4">
            {calibrations.map((cal) => (
              <div
                key={cal.calibration_id}
                className="rounded-xl border border-amber-200/80 bg-amber-50/40 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-base font-semibold text-stone-900">
                      “{cal.original_expression}”{' '}
                      <span className="text-sm font-normal text-stone-600">
                        ({cal.measurement_name})
                      </span>
                    </p>
                    <p className="mt-1 text-sm text-stone-800">
                      Observed range:{' '}
                      <span className="font-semibold">
                        {cal.observed_minimum} – {cal.observed_maximum} {cal.unit}
                      </span>{' '}
                      · avg {cal.observed_average} {cal.unit} ·{' '}
                      <span className="font-medium">{cal.sample_count} sample(s)</span>
                    </p>
                    <p className="mt-1 text-xs text-stone-600">
                      Samples: [{cal.observed_measurements.join(', ')}] {cal.unit}
                    </p>
                    {cal.measurement_context && (
                      <p className="mt-1 text-xs text-stone-600">{cal.measurement_context}</p>
                    )}
                    <p className="mt-1.5 text-[11px] text-amber-900/80">
                      {cal.disclaimer}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-1.5">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        cal.verification_status === 'confirmed'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-stone-200 text-stone-700'
                      }`}
                    >
                      {cal.verification_status === 'confirmed'
                        ? 'Family Confirmed'
                        : 'Observed (Unreviewed)'}
                    </span>
                    {cal.verification_status !== 'confirmed' && (
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => void handleVerify(cal.calibration_id)}
                      >
                        <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                        Confirm Range
                      </Button>
                    )}
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-amber-200/60 pt-3">
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    value={sampleInputs[cal.calibration_id] || ''}
                    onChange={(e) =>
                      setSampleInputs((prev) => ({
                        ...prev,
                        [cal.calibration_id]: e.target.value,
                      }))
                    }
                    placeholder={`Add another sample (${cal.unit})`}
                    className="w-48 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-sm"
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={addingSampleId === cal.calibration_id}
                    onClick={() => void handleAddSample(cal.calibration_id)}
                  >
                    + Add Sample
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Sensory Observations */}
      <Card>
        <div className="mb-4 flex items-center gap-2">
          <Eye className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Sensory Cues (Colour, Aroma, Texture)
            </h2>
            <p className="text-sm text-stone-600">
              Capture what “ready” looks, smells, or feels like in the cook’s own words.
            </p>
          </div>
        </div>

        <form onSubmit={handleCreateSensory} className="mb-4 grid gap-3 sm:grid-cols-3">
          <select
            value={sensoryType}
            onChange={(e) => setSensoryType(e.target.value as SensoryType)}
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
          >
            <option value="aroma">Aroma (Khushboo)</option>
            <option value="colour">Colour (Rang)</option>
            <option value="consistency">Consistency (Gaadhapan)</option>
            <option value="texture">Texture (Naram / Crispy)</option>
            <option value="sound">Sound (Sizzle / Chhanak)</option>
            <option value="visual_cue">Visual Cue</option>
          </select>
          <input
            type="text"
            required
            value={sensoryExpr}
            onChange={(e) => setSensoryExpr(e.target.value)}
            placeholder="Original phrase (e.g., Jab tak tel chhod de)"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm sm:col-span-2"
          />
          <input
            type="text"
            value={sensoryExplain}
            onChange={(e) => setSensoryExplain(e.target.value)}
            placeholder="What does it look/smell like in practice?"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm sm:col-span-2"
          />
          <Button type="submit" disabled={submittingSensory}>
            {submittingSensory ? 'Saving...' : 'Save Sensory Cue'}
          </Button>
        </form>

        {sensoryList.length > 0 && (
          <ul className="space-y-2">
            {sensoryList.map((s) => (
              <li
                key={s.observation_id}
                className="rounded-lg border border-stone-200 bg-stone-50 px-3 py-2.5 text-sm"
              >
                <span className="mr-2 rounded bg-amber-100 px-2 py-0.5 text-xs font-medium uppercase text-amber-900">
                  {s.sensory_type}
                </span>
                <span className="font-medium text-stone-900">“{s.original_expression}”</span>
                {s.contributor_explanation && (
                  <p className="mt-1 text-stone-700">{s.contributor_explanation}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Family Correction & Evidence Events */}
      <Card>
        <div className="mb-4 flex items-center gap-2">
          <Sparkles className="h-5 w-5 text-amber-700" />
          <div>
            <h2 className="text-lg font-semibold text-stone-900">
              Family Corrections & Tips (Evidence Log)
            </h2>
            <p className="text-sm text-stone-600">
              Record common mistakes, warnings, or tips so Recipe Debugger can cite real family evidence.
            </p>
          </div>
        </div>

        <form onSubmit={handleCreateEvent} className="mb-4 grid gap-3 sm:grid-cols-3">
          <select
            value={eventType}
            onChange={(e) => setEventType(e.target.value as CookingEventType)}
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
          >
            <option value="correction">Correction / Fix</option>
            <option value="failure">Common Failure</option>
            <option value="tip">Tip / Secret</option>
            <option value="observation">Observation</option>
          </select>
          <input
            type="text"
            required
            value={eventDesc}
            onChange={(e) => setEventDesc(e.target.value)}
            placeholder="e.g., Sticky kheer happens if rice isn't soaked or flame is high"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm sm:col-span-2"
          />
          <input
            type="text"
            value={eventQuote}
            onChange={(e) => setEventQuote(e.target.value)}
            placeholder="Original quote (e.g., Dheemi aanch par hilate raho)"
            className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm sm:col-span-2"
          />
          <Button type="submit" disabled={submittingEvent}>
            {submittingEvent ? 'Saving...' : 'Add Evidence Note'}
          </Button>
        </form>

        {events.length > 0 && (
          <ul className="space-y-2">
            {events.map((ev) => (
              <li
                key={ev.event_id}
                className="rounded-lg border border-stone-200 bg-stone-50 px-3 py-2.5 text-sm"
              >
                <span className="mr-2 rounded bg-stone-200 px-2 py-0.5 text-xs font-medium uppercase text-stone-800">
                  {ev.event_type}
                </span>
                <span className="text-stone-900">{ev.description}</span>
                {ev.original_statement && (
                  <p className="mt-1 text-xs italic text-stone-600">
                    “{ev.original_statement}”
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  KeyRound,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { PageHeader } from '@/components/ui/PageHeader';
import { ApiError } from '@/services/api';
import { withDevSession } from '@/services/devAuth';
import {
  acceptInvitation,
  acceptInvitationBySecret,
  validateInvitation,
  validateInvitationBySecret,
} from '@/services/familyService';
import { ApiFamilyMembership, ApiInvitationValidateResponse } from '@/types/api';

function formatInviteError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) {
      return err.detail || 'Too many invitation checks. Please wait a minute before trying again.';
    }
    return err.detail || err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return 'Unable to verify invitation right now.';
}

export function JoinFamilyPage() {
  const [searchParams] = useSearchParams();
  const initialFamilyId = searchParams.get('family')?.trim() ?? '';
  const initialToken = searchParams.get('token')?.trim() ?? '';
  const initialCode = (searchParams.get('code') || searchParams.get('invite') || '').trim();

  const [familyIdInput] = useState(initialFamilyId);
  const [secretInput, setSecretInput] = useState(initialToken || initialCode);
  const [isTokenSecret, setIsTokenSecret] = useState(Boolean(initialToken));
  const [relation, setRelation] = useState('');

  const [validation, setValidation] = useState<ApiInvitationValidateResponse | null>(null);
  const [membership, setMembership] = useState<ApiFamilyMembership | null>(null);
  const [validating, setValidating] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runValidation = useCallback(
    async (rawSecret: string, treatAsToken: boolean, explicitFamilyId: string) => {
      const cleaned = rawSecret.trim();
      if (!cleaned) {
        return;
      }

      setValidating(true);
      setError(null);
      setMembership(null);

      try {
        const payload = treatAsToken ? { token: cleaned } : { code: cleaned };
        const result = await withDevSession(() =>
          explicitFamilyId
            ? validateInvitation(explicitFamilyId, payload)
            : validateInvitationBySecret(payload)
        );
        setValidation(result);
      } catch (err) {
        setValidation(null);
        setError(formatInviteError(err));
      } finally {
        setValidating(false);
      }
    },
    []
  );

  useEffect(() => {
    if (initialToken || initialCode) {
      void runValidation(
        initialToken || initialCode,
        Boolean(initialToken),
        initialFamilyId
      );
    }
  }, [initialToken, initialCode, initialFamilyId, runValidation]);

  const handleValidateSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = secretInput.trim();
    if (!cleaned) {
      setError('Enter the invitation code or token shared by your family owner.');
      return;
    }
    const looksLikeToken = isTokenSecret && cleaned === initialToken;
    void runValidation(cleaned, looksLikeToken, looksLikeToken ? familyIdInput : '');
  };

  const handleAccept = async () => {
    if (!validation || !validation.can_accept || accepting) {
      return;
    }
    const cleaned = secretInput.trim();
    const payload = {
      ...(isTokenSecret && cleaned === initialToken ? { token: cleaned } : { code: cleaned }),
      ...(relation.trim() ? { relation: relation.trim() } : {}),
    };

    setAccepting(true);
    setError(null);
    try {
      const joined = await withDevSession(() =>
        validation.family_id
          ? acceptInvitation(validation.family_id, payload)
          : acceptInvitationBySecret(payload)
      );
      setMembership(joined);
    } catch (err) {
      setError(formatInviteError(err));
    } finally {
      setAccepting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        title="Join a Family Circle"
        subtitle="Verify your private invitation link or 8-character family code to become a member of your family's digital cookbook."
        actions={
          <Link to="/family">
            <Button variant="outline">My Family Circle</Button>
          </Link>
        }
      />

      {membership ? (
        <Card className="space-y-4 border-sage/45 bg-paper">
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-0.5 h-6 w-6 shrink-0 text-sage" />
            <div className="space-y-2">
              <h2 className="font-serif text-2xl font-semibold text-espresso">
                Welcome to {validation?.family_name ?? 'the Family Circle'}!
              </h2>
              <p className="text-sm leading-relaxed text-ink/80">
                Your membership ({membership.role}) has been activated. You can now browse shared
                recipes, record spoken memories, and ask Dadi questions from your family cookbook.
              </p>
              <div className="flex flex-wrap gap-3 pt-2">
                <Link to="/cookbook">
                  <Button variant="primary">
                    Open Family Cookbook
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                </Link>
                <Link to="/family">
                  <Button variant="outline">View Family Circle</Button>
                </Link>
              </div>
            </div>
          </div>
        </Card>
      ) : (
        <Card className="space-y-5">
          <form onSubmit={handleValidateSubmit} className="space-y-4">
            <div>
              <label
                htmlFor="join-invite-secret"
                className="flex items-center gap-1.5 text-sm font-medium text-espresso"
              >
                <KeyRound className="h-4 w-4 text-terracotta" />
                Invitation Code or Link Token
              </label>
              <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
                <input
                  id="join-invite-secret"
                  type="text"
                  value={secretInput}
                  onChange={(e) => {
                    setSecretInput(e.target.value);
                    setIsTokenSecret(false);
                    setValidation(null);
                    setError(null);
                  }}
                  placeholder="e.g., ABCD-1234"
                  className="min-w-0 flex-1 rounded-xl border border-sand/60 bg-ivory/70 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
                />
                <Button type="submit" variant="outline" disabled={validating || accepting}>
                  {validating ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <ShieldCheck className="h-4 w-4" />
                  )}
                  Verify Invitation
                </Button>
              </div>
            </div>
          </form>

          {error ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-terracotta/40 bg-terracotta/10 px-4 py-3 text-sm text-espresso"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
              <p>{error}</p>
            </div>
          ) : null}

          {validation ? (
            <div className="space-y-4 rounded-2xl border border-sand/50 bg-ivory/70 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-espresso">
                  <Users className="h-4 w-4 text-terracotta" />
                  <span>
                    {validation.valid && validation.family_name
                      ? validation.family_name
                      : 'Invitation Status'}
                  </span>
                </div>
                <span className="rounded-full border border-sand bg-paper px-2.5 py-0.5 text-xs font-semibold text-espresso">
                  {validation.status ?? (validation.valid ? 'VALID' : 'INVALID')}
                </span>
              </div>

              {validation.can_accept ? (
                <div className="space-y-3">
                  <p className="text-xs text-ink/75">
                    This invitation is ready to accept ({validation.remaining_uses} use
                    {validation.remaining_uses === 1 ? '' : 's'} remaining).
                  </p>
                  <div>
                    <label
                      htmlFor="join-relation"
                      className="block text-xs font-medium text-espresso"
                    >
                      Family relation <span className="font-normal text-ink/55">(optional)</span>
                    </label>
                    <input
                      id="join-relation"
                      type="text"
                      value={relation}
                      onChange={(e) => setRelation(e.target.value)}
                      placeholder="e.g., Granddaughter, Son, Niece"
                      maxLength={80}
                      className="mt-1 w-full rounded-xl border border-sand/60 bg-paper px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none"
                    />
                  </div>
                  <Button
                    variant="primary"
                    onClick={() => void handleAccept()}
                    disabled={accepting}
                  >
                    {accepting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <CheckCircle2 className="h-4 w-4" />
                    )}
                    {accepting ? 'Joining Family Circle…' : 'Accept & Join Family'}
                  </Button>
                </div>
              ) : validation.valid &&
                validation.requires_owner_approval &&
                validation.status === 'PENDING' ? (
                <div className="space-y-3 text-xs text-espresso">
                  <div className="flex items-start gap-2 rounded-xl border border-sand bg-paper p-3">
                    <Clock className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                    <div>
                      <p className="font-semibold">Awaiting Family Owner Approval</p>
                      <p className="mt-0.5 text-ink/75">
                        {validation.reason ||
                          'The family owner must approve this invitation before you can join.'}
                      </p>
                    </div>
                  </div>
                  <Button
                    variant="outline"
                    onClick={() =>
                      void runValidation(
                        secretInput,
                        isTokenSecret && secretInput.trim() === initialToken,
                        familyIdInput
                      )
                    }
                    disabled={validating}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Check Approval Status
                  </Button>
                </div>
              ) : (
                <div className="flex items-start gap-2 rounded-xl border border-terracotta/30 bg-paper p-3 text-xs text-espresso">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
                  <p>{validation.reason || 'This invitation cannot be accepted.'}</p>
                </div>
              )}
            </div>
          ) : null}
        </Card>
      )}
    </div>
  );
}

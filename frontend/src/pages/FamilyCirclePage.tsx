import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Crown,
  Info,
  KeyRound,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { getInitials } from '@/services/askDadiHelpers';
import { withDevSession } from '@/services/devAuth';
import {
  approveInvitation,
  createFamily,
  createInvitation,
  listFamilies,
  listFamilyMembers,
  listInvitations,
  revokeInvitation,
  updateFamily,
  getMyMembership,
} from '@/services/familyService';
import {
  ApiFamily,
  ApiFamilyMemberDetail,
  ApiFamilyMembership,
  ApiInvitation,
  ApiInvitationCreated,
  ApiUser,
  InvitationStatus,
} from '@/types/api';

function formatShortDate(isoString: string): string {
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString;
  }
  return parsed.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

function getInvitationBadgeClasses(status: InvitationStatus): string {
  switch (status) {
    case 'APPROVED':
      return 'bg-sage-light text-sage';
    case 'ACCEPTED':
      return 'bg-sage-light text-espresso';
    case 'REVOKED':
    case 'EXPIRED':
      return 'bg-terracotta/12 text-terracotta-dark';
    case 'PENDING':
    default:
      return 'bg-sand/30 text-espresso';
  }
}

export function FamilyCirclePage() {
  const [currentUser, setCurrentUser] = useState<ApiUser | null>(null);
  const [families, setFamilies] = useState<ApiFamily[]>([]);
  const [selectedFamilyId, setSelectedFamilyId] = useState<string | null>(null);
  const [members, setMembers] = useState<ApiFamilyMemberDetail[]>([]);
  const [myMembership, setMyMembership] = useState<ApiFamilyMembership | null>(null);
  const [invitations, setInvitations] = useState<ApiInvitation[]>([]);
  const [latestSecret, setLatestSecret] = useState<ApiInvitationCreated | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const [expiresInDays, setExpiresInDays] = useState(7);
  const [maxUses, setMaxUses] = useState(1);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [copiedTarget, setCopiedTarget] = useState<'code' | 'link' | null>(null);

  const [newFamilyName, setNewFamilyName] = useState('');
  const [newFamilyApproval, setNewFamilyApproval] = useState(true);

  const loadFamilyDetails = useCallback(async (familyId: string) => {
    const [memberList, membership] = await Promise.all([
      listFamilyMembers(familyId),
      getMyMembership(familyId),
    ]);
    setMembers(memberList);
    setMyMembership(membership);

    if (membership.role === 'OWNER') {
      const inviteList = await listInvitations(familyId);
      setInvitations(inviteList);
    } else {
      setInvitations([]);
    }
  }, []);

  const loadPageData = useCallback(
    async (preferredFamilyId?: string) => {
      setLoading(true);
      setLoadError(null);

      try {
        await withDevSession(async (session) => {
          setCurrentUser(session.user);
          const userFamilies = await listFamilies();
          setFamilies(userFamilies);

          if (userFamilies.length === 0) {
            setSelectedFamilyId(null);
            setMembers([]);
            setMyMembership(null);
            setInvitations([]);
            return;
          }

          const targetFamily =
            userFamilies.find((f) => f.family_id === preferredFamilyId) ?? userFamilies[0];
          setSelectedFamilyId(targetFamily.family_id);
          await loadFamilyDetails(targetFamily.family_id);
        });
      } catch (err: unknown) {
        const message =
          err instanceof Error
            ? err.message
            : 'Unable to load family circle data from the backend.';
        setLoadError(message);
      } finally {
        setLoading(false);
      }
    },
    [loadFamilyDetails]
  );

  useEffect(() => {
    void loadPageData();
  }, [loadPageData]);

  const activeFamily = families.find((f) => f.family_id === selectedFamilyId) ?? null;
  const ownerMember = members.find((m) => m.role === 'OWNER') ?? null;
  const isOwner = myMembership?.role === 'OWNER';

  const shareableLink =
    activeFamily && latestSecret
      ? `${window.location.origin}/join?family=${encodeURIComponent(
          activeFamily.family_id
        )}&token=${encodeURIComponent(latestSecret.invitation_token)}`
      : '';

  const handleSelectFamily = async (familyId: string) => {
    setSelectedFamilyId(familyId);
    setLatestSecret(null);
    setActionFeedback(null);
    setBusyAction('switch-family');
    try {
      await loadFamilyDetails(familyId);
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message:
          err instanceof Error ? err.message : 'Unable to switch to selected family.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreateFamily = async (event: FormEvent) => {
    event.preventDefault();
    const cleaned = newFamilyName.trim();
    if (!cleaned) {
      setActionFeedback({
        type: 'error',
        message: 'Please enter a family name before creating a space.',
      });
      return;
    }

    setBusyAction('create-family');
    setActionFeedback(null);
    try {
      const created = await createFamily({
        family_name: cleaned,
        require_owner_approval: newFamilyApproval,
      });
      setNewFamilyName('');
      setActionFeedback({
        type: 'success',
        message: `Created "${created.family_name}".`,
      });
      await loadPageData(created.family_id);
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to create family.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreateInvitation = async () => {
    if (!activeFamily) {
      return;
    }
    setBusyAction('create-invite');
    setActionFeedback(null);
    setCopiedTarget(null);

    try {
      const created = await createInvitation(activeFamily.family_id, {
        expires_in_days: expiresInDays,
        max_uses: maxUses,
      });
      setLatestSecret(created);
      setInvitations((prev) => [created, ...prev]);
      setActionFeedback({
        type: 'success',
        message:
          'Created invitation. Copy the code or link now—only its SHA-256 hash is stored on the server.',
      });
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to create invitation.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleToggleOwnerApproval = async () => {
    if (!activeFamily) {
      return;
    }
    setBusyAction('toggle-approval');
    setActionFeedback(null);

    try {
      const updated = await updateFamily(activeFamily.family_id, {
        require_owner_approval: !activeFamily.require_owner_approval,
      });
      setFamilies((prev) =>
        prev.map((item) => (item.family_id === updated.family_id ? updated : item))
      );
      setActionFeedback({
        type: 'success',
        message: `Owner approval requirement ${
          updated.require_owner_approval ? 'enabled' : 'disabled'
        }.`,
      });
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message:
          err instanceof Error
            ? err.message
            : 'Unable to update family approval setting.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApproveInvitation = async (invitationId: string) => {
    if (!activeFamily) {
      return;
    }
    setBusyAction(`approve-${invitationId}`);
    setActionFeedback(null);

    try {
      const updated = await approveInvitation(activeFamily.family_id, invitationId);
      setInvitations((prev) =>
        prev.map((item) =>
          item.invitation_id === updated.invitation_id ? updated : item
        )
      );
      setActionFeedback({
        type: 'success',
        message: 'Invitation approved. An authenticated relative with the code can now accept it.',
      });
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to approve invitation.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRevokeInvitation = async (invitationId: string) => {
    if (!activeFamily) {
      return;
    }
    setBusyAction(`revoke-${invitationId}`);
    setActionFeedback(null);

    try {
      const updated = await revokeInvitation(activeFamily.family_id, invitationId);
      setInvitations((prev) =>
        prev.map((item) =>
          item.invitation_id === updated.invitation_id ? updated : item
        )
      );
      if (latestSecret?.invitation_id === updated.invitation_id) {
        setLatestSecret(null);
      }
      setActionFeedback({
        type: 'success',
        message: 'Invitation revoked and can no longer be used.',
      });
    } catch (err: unknown) {
      setActionFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to revoke invitation.',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const copyToClipboard = async (value: string, target: 'code' | 'link') => {
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error('Clipboard API unavailable');
      }
      await navigator.clipboard.writeText(value);
      setCopiedTarget(target);
      setActionFeedback({
        type: 'success',
        message: `Copied ${target === 'code' ? 'invitation code' : 'invitation link'} to clipboard.`,
      });
      window.setTimeout(() => setCopiedTarget(null), 2000);
    } catch {
      setActionFeedback({
        type: 'error',
        message: `Clipboard access unavailable in this browser. Copy manually: ${value}`,
      });
    }
  };

  return (
    <div className="space-y-8">
      <PageHeader
        title="Family Circle"
        subtitle="Manage your private family kitchen space, member roles, and secure invitation codes."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <Link to="/join">
              <Button variant="outline">
                <KeyRound className="h-4 w-4" />
                Join with Invite Code
              </Button>
            </Link>
            <Button
              variant="outline"
              onClick={() => void loadPageData(selectedFamilyId ?? undefined)}
              disabled={loading}
            >
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Link to="/profile">
              <Button variant="outline">My Profile &amp; Preferences</Button>
            </Link>
          </div>
        }
      />

      {/* Development Auth Notice */}
      <div
        role="note"
        className="flex items-start gap-3 rounded-2xl border border-sand/60 bg-paper px-4 py-3.5 text-sm text-espresso shadow-sm"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
        <p className="leading-relaxed">
          <span className="font-semibold">Connected to Local Backend API:</span>{' '}
          {currentUser ? (
            <>
              Signed in via local development bootstrap as{' '}
              <strong className="text-espresso">{currentUser.name}</strong> ({currentUser.email}
              ).
            </>
          ) : (
            'Using local development authentication bootstrap prior to Amazon Cognito integration.'
          )}
        </p>
      </div>

      {/* Loading State */}
      {loading ? (
        <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
          <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
          <span>Loading your family circle from the Andaaz Se API...</span>
        </Card>
      ) : loadError ? (
        <Card className="border-terracotta/40 bg-paper py-8">
          <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
              <div>
                <h2 className="font-serif text-xl font-semibold text-espresso">
                  Could not load Family Circle
                </h2>
                <p className="mt-1 text-sm text-ink/75">{loadError}</p>
              </div>
            </div>
            <Button variant="primary" onClick={() => void loadPageData()}>
              Try Again
            </Button>
          </div>
        </Card>
      ) : !activeFamily ? (
        /* Empty Family State */
        <Card className="mx-auto max-w-xl space-y-5 p-6 sm:p-8">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-full border border-sand/50 bg-ivory text-terracotta">
              <Users className="h-5 w-5" />
            </div>
            <div>
              <h2 className="font-serif text-2xl font-semibold text-espresso">
                Create your first Family Circle
              </h2>
              <p className="text-sm text-ink/70">
                You are not part of a family space yet. Start one below.
              </p>
            </div>
          </div>

          <form onSubmit={(e) => void handleCreateFamily(e)} className="space-y-4">
            <div>
              <label htmlFor="new-family-name" className="block text-sm font-medium text-espresso">
                Family name
              </label>
              <input
                id="new-family-name"
                type="text"
                value={newFamilyName}
                onChange={(e) => setNewFamilyName(e.target.value)}
                placeholder="e.g., Mehta Parivaar Kitchen"
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
              />
            </div>

            <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-sand/40 bg-ivory/60 p-3.5 text-sm">
              <span className="font-medium text-espresso">
                Require owner approval before invited relatives join
              </span>
              <input
                type="checkbox"
                checked={newFamilyApproval}
                onChange={(e) => setNewFamilyApproval(e.target.checked)}
                className="h-4 w-4 accent-terracotta"
              />
            </label>

            <Button
              type="submit"
              variant="primary"
              disabled={busyAction === 'create-family'}
              className="w-full"
            >
              <Plus className="h-4 w-4" />
              Create Family Space
            </Button>
          </form>
        </Card>
      ) : (
        <>
          {actionFeedback ? (
            <div
              role={actionFeedback.type === 'error' ? 'alert' : 'status'}
              className={`flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-sm ${
                actionFeedback.type === 'error'
                  ? 'border-terracotta/40 bg-terracotta/10 text-terracotta-dark'
                  : 'border-sage/40 bg-sage-light text-espresso'
              }`}
            >
              {actionFeedback.type === 'error' ? (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              ) : (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
              )}
              <span>{actionFeedback.message}</span>
            </div>
          ) : null}

          {/* Family Summary Card */}
          <Card className="p-6 sm:p-8">
            <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-sage-light px-3 py-1 text-xs font-medium text-sage">
                    <Users className="h-3.5 w-3.5" />
                    {members.length} {members.length === 1 ? 'member' : 'members'}
                  </span>
                  {ownerMember ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-sand/50 bg-ivory px-3 py-1 text-xs font-medium text-espresso">
                      <Crown className="h-3.5 w-3.5 text-terracotta" />
                      Owner: {ownerMember.user_name}
                    </span>
                  ) : null}
                  {myMembership ? (
                    <span className="rounded-full border border-sand/50 bg-paper px-3 py-1 text-xs font-medium text-espresso">
                      Your Role: {myMembership.role}
                    </span>
                  ) : null}
                </div>
                <h2 className="mt-3 font-serif text-2xl font-semibold text-espresso sm:text-3xl">
                  {activeFamily.family_name}
                </h2>
                <p className="mt-1.5 text-xs text-ink/60">
                  Created {formatShortDate(activeFamily.created_at)} &middot; Approval policy:{' '}
                  {activeFamily.require_owner_approval
                    ? 'Owner approval required'
                    : 'Direct acceptance enabled'}
                </p>
              </div>

              {families.length > 1 ? (
                <div className="sm:min-w-56">
                  <label
                    htmlFor="family-switcher"
                    className="block text-xs font-medium text-espresso"
                  >
                    Switch family space
                  </label>
                  <select
                    id="family-switcher"
                    value={activeFamily.family_id}
                    onChange={(e) => void handleSelectFamily(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-sand/60 bg-ivory/70 px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none"
                  >
                    {families.map((fam) => (
                      <option key={fam.family_id} value={fam.family_id}>
                        {fam.family_name}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
            </div>
          </Card>

          <div className="grid gap-8 lg:grid-cols-12">
            {/* Members Directory */}
            <section aria-labelledby="members-heading" className="space-y-4 lg:col-span-7">
              <div className="flex items-baseline justify-between">
                <h2 id="members-heading" className="font-serif text-2xl font-semibold text-espresso">
                  Family Members
                </h2>
                <span className="text-xs text-ink/60">{members.length} active</span>
              </div>

              {members.length === 0 ? (
                <Card className="py-8 text-center text-sm text-ink/70">
                  No members found in this family space.
                </Card>
              ) : (
                <div className="grid gap-4 sm:grid-cols-2">
                  {members.map((member) => {
                    const memberIsOwner = member.role === 'OWNER';
                    return (
                      <Card key={member.membership_id} className="flex items-start gap-4 p-5">
                        <div
                          aria-hidden="true"
                          className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full font-serif text-base font-semibold ${
                            memberIsOwner
                              ? 'bg-terracotta text-paper shadow-sm'
                              : 'border border-sand/60 bg-ivory text-espresso'
                          }`}
                        >
                          {getInitials(member.user_name)}
                        </div>

                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h3 className="truncate font-serif text-lg font-semibold text-espresso">
                              {member.user_name}
                            </h3>
                            <span
                              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                                memberIsOwner
                                  ? 'border-terracotta/30 bg-terracotta/12 text-terracotta-dark'
                                  : 'border-sage/30 bg-sage-light text-sage'
                              }`}
                            >
                              {memberIsOwner ? <Crown className="h-3 w-3" /> : null}
                              {member.role}
                            </span>
                          </div>
                          <p className="mt-0.5 text-xs font-medium text-ink/70">
                            {member.relation ?? 'Family Member'}
                          </p>
                          <p className="mt-1 truncate text-xs text-ink/55">{member.user_email}</p>
                        </div>
                      </Card>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Invitations & Owner Controls */}
            <div className="space-y-6 lg:col-span-5">
              {isOwner ? (
                <>
                  <Card className="space-y-5">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-ivory text-terracotta">
                        <KeyRound className="h-4 w-4" />
                      </div>
                      <div>
                        <h2 className="font-serif text-xl font-semibold text-espresso">
                          Create Family Invitation
                        </h2>
                        <p className="text-xs text-ink/65">
                          Generates a random secret; only SHA-256 hashes are persisted.
                        </p>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label
                          htmlFor="invite-expiry-days"
                          className="block text-xs font-medium text-espresso"
                        >
                          Expires in (days)
                        </label>
                        <input
                          id="invite-expiry-days"
                          type="number"
                          min={1}
                          max={30}
                          value={expiresInDays}
                          onChange={(e) => {
                            const val = Number.parseInt(e.target.value, 10);
                            setExpiresInDays(
                              Number.isNaN(val) ? 7 : Math.min(30, Math.max(1, val))
                            );
                          }}
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="invite-max-uses"
                          className="block text-xs font-medium text-espresso"
                        >
                          Max uses
                        </label>
                        <input
                          id="invite-max-uses"
                          type="number"
                          min={1}
                          max={25}
                          value={maxUses}
                          onChange={(e) => {
                            const val = Number.parseInt(e.target.value, 10);
                            setMaxUses(Number.isNaN(val) ? 1 : Math.min(25, Math.max(1, val)));
                          }}
                          className="mt-1 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3 py-2 text-sm text-ink focus:border-terracotta focus:outline-none"
                        />
                      </div>
                    </div>

                    <Button
                      variant="primary"
                      onClick={() => void handleCreateInvitation()}
                      disabled={busyAction === 'create-invite'}
                      className="w-full"
                    >
                      {busyAction === 'create-invite' ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Plus className="h-4 w-4" />
                      )}
                      Generate Invitation
                    </Button>

                    {latestSecret ? (
                      <div className="space-y-3 rounded-2xl border border-sand/50 bg-ivory/80 p-4">
                        <p className="text-xs font-medium text-espresso">
                          New invitation secret (shown once—save or share it now):
                        </p>

                        <div className="flex items-center justify-between gap-3 rounded-xl border border-sand/50 bg-paper px-3.5 py-2.5">
                          <code className="font-mono text-base font-semibold tracking-widest text-espresso">
                            {latestSecret.invitation_code}
                          </code>
                          <Button
                            variant="outline"
                            onClick={() =>
                              void copyToClipboard(latestSecret.invitation_code, 'code')
                            }
                            className="px-3 py-1.5 text-xs"
                          >
                            {copiedTarget === 'code' ? (
                              <Check className="h-3.5 w-3.5 text-sage" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                            Copy Code
                          </Button>
                        </div>

                        <div className="space-y-1.5">
                          <span className="flex items-center gap-1.5 text-xs font-medium text-ink/65">
                            <Link2 className="h-3.5 w-3.5 text-sage" />
                            Shareable invitation link
                          </span>
                          <div className="flex items-center gap-2">
                            <input
                              type="text"
                              readOnly
                              aria-label="Shareable family invitation link"
                              value={shareableLink}
                              className="min-w-0 flex-1 rounded-xl border border-sand/50 bg-paper px-3 py-2 text-xs text-ink/80 focus:outline-none"
                            />
                            <Button
                              variant="primary"
                              onClick={() => void copyToClipboard(shareableLink, 'link')}
                              className="shrink-0 px-3 py-2 text-xs"
                            >
                              {copiedTarget === 'link' ? (
                                <Check className="h-3.5 w-3.5" />
                              ) : (
                                <Copy className="h-3.5 w-3.5" />
                              )}
                              Copy Link
                            </Button>
                          </div>
                        </div>
                      </div>
                    ) : null}

                    {/* Owner Approval Toggle */}
                    <div className="flex items-start justify-between gap-4 rounded-xl border border-sand/40 bg-ivory/60 p-3.5">
                      <div>
                        <div className="flex items-center gap-1.5 text-sm font-medium text-espresso">
                          <ShieldCheck className="h-4 w-4 text-sage" />
                          Require Owner approval
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-ink/65">
                          When enabled, invitations start as PENDING and require Owner approval
                          before acceptance.
                        </p>
                      </div>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={activeFamily.require_owner_approval}
                        aria-label="Require Owner approval before joining"
                        disabled={busyAction === 'toggle-approval'}
                        onClick={() => void handleToggleOwnerApproval()}
                        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta disabled:opacity-50 ${
                          activeFamily.require_owner_approval ? 'bg-terracotta' : 'bg-sand/60'
                        }`}
                      >
                        <span
                          className={`inline-block h-5 w-5 transform rounded-full bg-paper shadow transition-transform ${
                            activeFamily.require_owner_approval
                              ? 'translate-x-5'
                              : 'translate-x-0'
                          }`}
                        />
                      </button>
                    </div>
                  </Card>

                  {/* Invitations List */}
                  <Card className="space-y-4">
                    <div className="flex items-baseline justify-between border-b border-sand/30 pb-3">
                      <h2 className="font-serif text-xl font-semibold text-espresso">
                        Family Invitations
                      </h2>
                      <span className="text-xs text-ink/60">{invitations.length} total</span>
                    </div>

                    {invitations.length === 0 ? (
                      <div className="rounded-xl bg-ivory/70 p-4 text-center text-sm text-ink/70">
                        No invitations created yet for {activeFamily.family_name}.
                      </div>
                    ) : (
                      <ul className="space-y-3">
                        {invitations.map((invite) => {
                          const canApprove = invite.status === 'PENDING';
                          const canRevoke =
                            invite.status === 'PENDING' || invite.status === 'APPROVED';

                          return (
                            <li
                              key={invite.invitation_id}
                              className="rounded-xl border border-sand/40 bg-ivory/60 p-3.5"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <div className="min-w-0">
                                  <p className="truncate font-mono text-xs font-medium text-espresso">
                                    ID: {invite.invitation_id.slice(0, 8)}&hellip;
                                  </p>
                                  <p className="mt-1 text-xs text-ink/65">
                                    Uses: {invite.uses_count}/{invite.max_uses} &middot; Expires{' '}
                                    {formatShortDate(invite.expires_at)}
                                  </p>
                                </div>
                                <span
                                  className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${getInvitationBadgeClasses(
                                    invite.status
                                  )}`}
                                >
                                  {invite.status}
                                </span>
                              </div>

                              {canApprove || canRevoke ? (
                                <div className="mt-3 flex flex-wrap gap-2">
                                  {canApprove ? (
                                    <Button
                                      variant="outline"
                                      disabled={
                                        busyAction === `approve-${invite.invitation_id}`
                                      }
                                      onClick={() =>
                                        void handleApproveInvitation(invite.invitation_id)
                                      }
                                      className="px-2.5 py-1 text-xs"
                                    >
                                      <UserCheck className="h-3.5 w-3.5 text-sage" />
                                      Approve
                                    </Button>
                                  ) : null}
                                  {canRevoke ? (
                                    <Button
                                      variant="ghost"
                                      disabled={
                                        busyAction === `revoke-${invite.invitation_id}`
                                      }
                                      onClick={() =>
                                        void handleRevokeInvitation(invite.invitation_id)
                                      }
                                      className="px-2.5 py-1 text-xs text-terracotta hover:bg-terracotta/10"
                                    >
                                      <Trash2 className="h-3.5 w-3.5" />
                                      Revoke
                                    </Button>
                                  ) : null}
                                </div>
                              ) : null}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </Card>
                </>
              ) : (
                <Card className="space-y-3">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-espresso/75">
                    <ShieldCheck className="h-4 w-4 text-sage" />
                    Invitation Permissions
                  </div>
                  <p className="text-sm leading-relaxed text-ink/75">
                    Only the family owner ({ownerMember?.user_name ?? 'Owner'}) can generate,
                    approve, or revoke invitations for {activeFamily.family_name}.
                  </p>
                </Card>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

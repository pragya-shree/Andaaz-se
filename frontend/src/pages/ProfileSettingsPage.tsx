import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Info,
  KeyRound,
  Loader2,
  LogOut,
  Save,
  Users,
} from 'lucide-react';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { useApiHealth } from '@/hooks/useApiHealth';
import { getInitials } from '@/services/askDadiHelpers';
import { changeLocalPassword, signOutSession } from '@/services/authSession';
import { withDevSession } from '@/services/devAuth';
import {
  getMyMembership,
  listFamilies,
  listFamilyMembers,
} from '@/services/familyService';
import { getMyProfile, updateMyProfile } from '@/services/userService';
import {
  ApiFamily,
  ApiFamilyMembership,
  ApiUser,
} from '@/types/api';

const LOCAL_PREF_STORAGE_KEY = 'andaaz_se_local_prefs';
const LANGUAGE_OPTIONS = ['Hindi', 'English', 'Hinglish'] as const;

interface LocalUiPreferences {
  highlightTraditionalMeasures: boolean;
  familyDigestPreview: boolean;
}

function loadLocalPreferences(): LocalUiPreferences {
  try {
    const raw = window.localStorage.getItem(LOCAL_PREF_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<LocalUiPreferences>;
      return {
        highlightTraditionalMeasures: parsed.highlightTraditionalMeasures ?? true,
        familyDigestPreview: parsed.familyDigestPreview ?? true,
      };
    }
  } catch {
    // Ignore storage restriction errors.
  }
  return {
    highlightTraditionalMeasures: true,
    familyDigestPreview: true,
  };
}

export function ProfileSettingsPage() {
  const navigate = useNavigate();
  const { health, loading: healthLoading, error: healthError } = useApiHealth();

  const [user, setUser] = useState<ApiUser | null>(null);
  const [authModeLabel, setAuthModeLabel] = useState<string>('development');
  const [family, setFamily] = useState<ApiFamily | null>(null);
  const [membership, setMembership] = useState<ApiFamilyMembership | null>(null);
  const [ownerName, setOwnerName] = useState<string | null>(null);

  const [displayName, setDisplayName] = useState('');
  const [preferredLanguage, setPreferredLanguage] = useState('Hinglish');

  const [loadingProfile, setLoadingProfile] = useState(true);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [savingProfile, setSavingProfile] = useState(false);
  const [saveProfileFeedback, setSaveProfileFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const [prefs, setPrefs] = useState<LocalUiPreferences>(() => loadLocalPreferences());
  const [prefsFeedback, setPrefsFeedback] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [changingPassword, setChangingPassword] = useState(false);
  const [passwordFeedback, setPasswordFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const loadProfile = useCallback(async () => {
    setLoadingProfile(true);
    setProfileError(null);
    setSaveProfileFeedback(null);

    try {
      await withDevSession(async () => {
        const [me, families] = await Promise.all([getMyProfile(), listFamilies()]);
        setUser(me.user);
        setAuthModeLabel(me.auth_mode);
        setDisplayName(me.user.name);
        setPreferredLanguage(me.user.preferred_language);

        const activeFamily = families[0] ?? null;
        setFamily(activeFamily);

        if (!activeFamily) {
          setMembership(null);
          setOwnerName(null);
          return;
        }

        const [myMembership, members] = await Promise.all([
          getMyMembership(activeFamily.family_id),
          listFamilyMembers(activeFamily.family_id),
        ]);
        setMembership(myMembership);
        const owner = members.find((m) => m.role === 'OWNER');
        setOwnerName(owner?.user_name ?? null);
      });
    } catch (err: unknown) {
      setUser(null);
      setFamily(null);
      setMembership(null);
      setOwnerName(null);
      setProfileError(
        err instanceof Error
          ? err.message
          : 'Unable to load profile information from the backend.'
      );
    } finally {
      setLoadingProfile(false);
    }
  }, []);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  const handleSaveProfile = async (event: FormEvent) => {
    event.preventDefault();
    setSaveProfileFeedback(null);

    const cleanedName = displayName.trim();
    const cleanedLang = preferredLanguage.trim();

    if (cleanedName.length < 2) {
      setSaveProfileFeedback({
        type: 'error',
        message: 'Display name must be at least 2 characters.',
      });
      return;
    }

    if (cleanedLang.length < 2) {
      setSaveProfileFeedback({
        type: 'error',
        message: 'Preferred language must be selected.',
      });
      return;
    }

    setSavingProfile(true);
    try {
      const updated = await updateMyProfile({
        name: cleanedName,
        preferred_language: cleanedLang,
      });
      setUser(updated);
      setDisplayName(updated.name);
      setPreferredLanguage(updated.preferred_language);
      setSaveProfileFeedback({
        type: 'success',
        message: `Profile updated for "${updated.name}" (${updated.preferred_language}).`,
      });
    } catch (err: unknown) {
      setSaveProfileFeedback({
        type: 'error',
        message:
          err instanceof Error
            ? err.message
            : 'Unable to save profile changes to the backend.',
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveLocalPreferences = (event: FormEvent) => {
    event.preventDefault();
    try {
      window.localStorage.setItem(LOCAL_PREF_STORAGE_KEY, JSON.stringify(prefs));
    } catch {
      // Ignore storage failures and keep state in memory.
    }
    setPrefsFeedback(
      'Saved display preferences locally in this browser (UI-only settings; not stored on the backend).'
    );
  };

  const handleChangePassword = async (event: FormEvent) => {
    event.preventDefault();
    setPasswordFeedback(null);

    if (!currentPassword) {
      setPasswordFeedback({
        type: 'error',
        message: 'Please enter your current password.',
      });
      return;
    }

    if (newPassword.length < 8) {
      setPasswordFeedback({
        type: 'error',
        message: 'New password must be at least 8 characters.',
      });
      return;
    }

    setChangingPassword(true);
    try {
      await changeLocalPassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setPasswordFeedback({
        type: 'success',
        message: 'Password updated and your session token has been refreshed.',
      });
    } catch (err: unknown) {
      setPasswordFeedback({
        type: 'error',
        message:
          err instanceof Error ? err.message : 'Unable to update your password.',
      });
    } finally {
      setChangingPassword(false);
    }
  };

  const handleSignOut = () => {
    void signOutSession().finally(() => {
      setUser(null);
      setFamily(null);
      setMembership(null);
      setOwnerName(null);
      navigate('/login', { replace: true });
    });
  };

  return (
    <div className="space-y-8">
      <PageHeader
        title="Profile & Settings"
        subtitle="Manage your persisted cookbook profile, spoken language preference, and local display settings."
        actions={
          <Button variant="outline" onClick={handleSignOut}>
            <LogOut className="h-4 w-4" />
            Sign Out
          </Button>
        }
      />

      <div
        role="note"
        className="flex items-start gap-3 rounded-2xl border border-sand/60 bg-paper px-4 py-3.5 text-sm text-espresso shadow-sm"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
        <p className="leading-relaxed">
          <span className="font-semibold">
            {authModeLabel === 'cognito'
              ? 'Amazon Cognito Session:'
              : authModeLabel === 'local'
                ? 'Email & Password Session:'
                : 'Local Dev Session:'}
          </span>{' '}
          Your display name and preferred language are loaded from and saved to the FastAPI backend.
          Email address and membership roles remain protected.
        </p>
      </div>

      {loadingProfile ? (
        <Card className="flex items-center justify-center gap-3 py-14 text-sm text-espresso">
          <Loader2 className="h-5 w-5 animate-spin text-terracotta" />
          <span>Loading your profile from the backend...</span>
        </Card>
      ) : profileError || !user ? (
        <Card className="border-terracotta/40 py-8">
          <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-terracotta" />
              <div>
                <h2 className="font-serif text-xl font-semibold text-espresso">
                  Could not load profile
                </h2>
                <p className="mt-1 text-sm text-ink/75">
                  {profileError ?? 'No active authenticated session found.'}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-3">
              <Button variant="outline" onClick={() => void loadProfile()}>
                Try Again
              </Button>
              <Button variant="primary" onClick={handleSignOut}>
                Go to Sign In
              </Button>
            </div>
          </div>
        </Card>
      ) : (
        <div className="grid gap-8 lg:grid-cols-12">
          {/* Left: Editable Backend Profile + Local-Only UI Preferences */}
          <div className="space-y-6 lg:col-span-7">
            <form onSubmit={(e) => void handleSaveProfile(e)} noValidate>
              <Card className="space-y-6">
                <div className="flex flex-wrap items-center gap-4 border-b border-sand/30 pb-5">
                  <div
                    aria-hidden="true"
                    className="flex h-16 w-16 shrink-0 items-center justify-center rounded-full bg-terracotta font-serif text-xl font-semibold text-paper shadow-sm"
                  >
                    {getInitials(displayName.trim() || user.name)}
                  </div>
                  <div className="min-w-0">
                    <h2 className="truncate font-serif text-2xl font-semibold text-espresso">
                      {user.name}
                    </h2>
                    <p className="truncate text-sm text-ink/70">{user.email}</p>
                  </div>
                </div>

                {saveProfileFeedback ? (
                  <div
                    role={saveProfileFeedback.type === 'error' ? 'alert' : 'status'}
                    className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm ${
                      saveProfileFeedback.type === 'error'
                        ? 'border-terracotta/40 bg-terracotta/10 text-terracotta-dark'
                        : 'border-sage/40 bg-sage-light text-espresso'
                    }`}
                  >
                    {saveProfileFeedback.type === 'error' ? (
                      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    ) : (
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                    )}
                    <span>{saveProfileFeedback.message}</span>
                  </div>
                ) : null}

                <div>
                  <label htmlFor="profile-name" className="block text-sm font-medium text-espresso">
                    Display name
                  </label>
                  <input
                    id="profile-name"
                    type="text"
                    value={displayName}
                    onChange={(e) => {
                      setDisplayName(e.target.value);
                      setSaveProfileFeedback(null);
                    }}
                    className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none focus:ring-2 focus:ring-terracotta/20"
                  />
                </div>

                <div>
                  <label htmlFor="profile-email" className="block text-sm font-medium text-espresso">
                    Email address
                  </label>
                  <input
                    id="profile-email"
                    type="email"
                    value={user.email}
                    readOnly
                    className="mt-1.5 w-full cursor-not-allowed rounded-xl border border-sand/40 bg-ivory px-3.5 py-2.5 text-sm text-ink/65"
                  />
                  <p className="mt-1 text-xs text-ink/60">
                    Email is managed by your authentication identity and cannot be changed here.
                  </p>
                </div>

                <div>
                  <span className="block text-sm font-medium text-espresso">
                    Preferred cookbook language
                  </span>
                  <div
                    className="mt-2 grid grid-cols-3 gap-2"
                    role="group"
                    aria-label="Preferred language"
                  >
                    {LANGUAGE_OPTIONS.map((lang) => {
                      const active = preferredLanguage === lang;
                      return (
                        <button
                          key={lang}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            setPreferredLanguage(lang);
                            setSaveProfileFeedback(null);
                          }}
                          className={`rounded-xl px-3 py-2 text-sm font-medium transition-colors ${
                            active
                              ? 'bg-terracotta text-paper shadow-sm'
                              : 'border border-sand/50 bg-ivory/70 text-espresso hover:bg-ivory-dark'
                          }`}
                        >
                          {lang}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-sand/30 pt-4">
                  <span className="truncate font-mono text-xs text-ink/55">
                    User ID: {user.user_id}
                  </span>
                  <Button type="submit" variant="primary" disabled={savingProfile}>
                    {savingProfile ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Save className="h-4 w-4" />
                    )}
                    {savingProfile ? 'Saving...' : 'Save Profile'}
                  </Button>
                </div>
              </Card>
            </form>

            {authModeLabel === 'local' ? (
              <form onSubmit={(e) => void handleChangePassword(e)} noValidate>
                <Card className="space-y-4">
                  <div className="flex items-center gap-2.5">
                    <KeyRound className="h-4 w-4 text-terracotta" />
                    <h3 className="font-serif text-xl font-semibold text-espresso">
                      Change Password
                    </h3>
                  </div>

                  {passwordFeedback ? (
                    <div
                      role={passwordFeedback.type === 'error' ? 'alert' : 'status'}
                      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs sm:text-sm ${
                        passwordFeedback.type === 'error'
                          ? 'border-terracotta/40 bg-terracotta/10 text-terracotta-dark'
                          : 'border-sage/40 bg-sage-light text-espresso'
                      }`}
                    >
                      {passwordFeedback.type === 'error' ? (
                        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                      ) : (
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                      )}
                      <span>{passwordFeedback.message}</span>
                    </div>
                  ) : null}

                  <div>
                    <label
                      htmlFor="current-password"
                      className="block text-sm font-medium text-espresso"
                    >
                      Current password
                    </label>
                    <input
                      id="current-password"
                      type="password"
                      autoComplete="current-password"
                      value={currentPassword}
                      onChange={(e) => {
                        setCurrentPassword(e.target.value);
                        setPasswordFeedback(null);
                      }}
                      className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none focus:ring-2 focus:ring-terracotta/20"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="new-password"
                      className="block text-sm font-medium text-espresso"
                    >
                      New password
                    </label>
                    <input
                      id="new-password"
                      type="password"
                      autoComplete="new-password"
                      value={newPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value);
                        setPasswordFeedback(null);
                      }}
                      placeholder="At least 8 characters"
                      className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none focus:ring-2 focus:ring-terracotta/20"
                    />
                  </div>

                  <div className="flex justify-end pt-1">
                    <Button type="submit" variant="outline" disabled={changingPassword}>
                      {changingPassword ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <KeyRound className="h-4 w-4" />
                      )}
                      {changingPassword ? 'Updating...' : 'Update Password'}
                    </Button>
                  </div>
                </Card>
              </form>
            ) : null}

            <form onSubmit={handleSaveLocalPreferences}>
              <Card className="space-y-4">
                <div>
                  <h3 className="font-serif text-xl font-semibold text-espresso">
                    Local Display Preferences
                  </h3>
                  <p className="mt-1 text-xs text-ink/65">
                    Stored in this browser&apos;s localStorage only — not synced to the backend.
                  </p>
                </div>

                {prefsFeedback ? (
                  <div
                    role="status"
                    className="flex items-start gap-2.5 rounded-xl border border-sage/40 bg-sage-light px-3.5 py-2.5 text-xs text-espresso sm:text-sm"
                  >
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                    <span>{prefsFeedback}</span>
                  </div>
                ) : null}

                <label className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-sand/40 bg-ivory/60 p-3.5">
                  <div>
                    <span className="block text-sm font-medium text-espresso">
                      Highlight traditional measures
                    </span>
                    <span className="mt-0.5 block text-xs text-ink/65">
                      Keep spoken phrases like &ldquo;thoda sa&rdquo; and &ldquo;andaaz se&rdquo;
                      prominent alongside quantities.
                    </span>
                  </div>
                  <input
                    type="checkbox"
                    checked={prefs.highlightTraditionalMeasures}
                    onChange={(e) => {
                      setPrefs((prev) => ({
                        ...prev,
                        highlightTraditionalMeasures: e.target.checked,
                      }));
                      setPrefsFeedback(null);
                    }}
                    className="mt-1 h-4 w-4 accent-terracotta"
                  />
                </label>

                <label className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-sand/40 bg-ivory/60 p-3.5">
                  <div>
                    <span className="block text-sm font-medium text-espresso">
                      Family recipe updates banner (local preview)
                    </span>
                    <span className="mt-0.5 block text-xs text-ink/65">
                      Browser-only preference placeholder for future family notifications.
                    </span>
                  </div>
                  <input
                    type="checkbox"
                    checked={prefs.familyDigestPreview}
                    onChange={(e) => {
                      setPrefs((prev) => ({
                        ...prev,
                        familyDigestPreview: e.target.checked,
                      }));
                      setPrefsFeedback(null);
                    }}
                    className="mt-1 h-4 w-4 accent-terracotta"
                  />
                </label>

                <div className="flex justify-end pt-1">
                  <Button type="submit" variant="outline">
                    <Save className="h-4 w-4" />
                    Save Local Preferences
                  </Button>
                </div>
              </Card>
            </form>
          </div>

          {/* Right: Family Membership & Backend Diagnostics */}
          <div className="space-y-6 lg:col-span-5">
            <Card className="space-y-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-ivory text-terracotta">
                  <Users className="h-4 w-4" />
                </div>
                <h2 className="font-serif text-xl font-semibold text-espresso">
                  Family Membership
                </h2>
              </div>

              {family && membership ? (
                <dl className="grid grid-cols-2 gap-3 rounded-xl bg-ivory/80 p-4 text-xs sm:text-sm">
                  <dt className="font-medium text-espresso">Family Space</dt>
                  <dd className="text-ink/85">{family.family_name}</dd>
                  <dt className="font-medium text-espresso">Your Role</dt>
                  <dd className="font-semibold text-sage">{membership.role}</dd>
                  <dt className="font-medium text-espresso">Relation</dt>
                  <dd className="text-ink/85">{membership.relation ?? 'Family Member'}</dd>
                  <dt className="font-medium text-espresso">Owner</dt>
                  <dd className="text-ink/85">{ownerName ?? 'Family Owner'}</dd>
                </dl>
              ) : (
                <p className="rounded-xl bg-ivory/80 p-4 text-sm text-ink/75">
                  You are not currently a member of any family space.
                </p>
              )}

              <Link to="/family" className="block">
                <Button variant="outline" className="w-full">
                  Manage Family Circle
                </Button>
              </Link>
            </Card>

            <Card>
              <h2 className="font-serif text-xl font-semibold text-espresso">
                Backend Connection
              </h2>
              <div className="mt-3 text-sm text-ink/80">
                {healthLoading ? (
                  <p>Checking FastAPI backend status...</p>
                ) : healthError ? (
                  <p className="text-terracotta">
                    Backend not reachable ({healthError}). Verify <code>VITE_API_BASE_URL</code>{' '}
                    matches your running FastAPI port.
                  </p>
                ) : health ? (
                  <dl className="grid grid-cols-2 gap-2 rounded-xl bg-ivory p-3.5 text-xs sm:text-sm">
                    <dt className="font-medium text-espresso">Status</dt>
                    <dd className="font-semibold text-sage">{health.status}</dd>
                    <dt className="font-medium text-espresso">Service</dt>
                    <dd>{health.service}</dd>
                    <dt className="font-medium text-espresso">Environment</dt>
                    <dd>{health.environment}</dd>
                    <dt className="font-medium text-espresso">Cloud Mode</dt>
                    <dd>{health.aws_mode}</dd>
                  </dl>
                ) : null}
              </div>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

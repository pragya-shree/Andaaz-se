import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Amplify } from 'aws-amplify';
import * as amplifyAuth from 'aws-amplify/auth';
import { ProtectedRoute } from '@/components/ProtectedRoute';
import { LoginPage } from '@/pages/LoginPage';
import { apiClient } from '@/services/api';
import { signOutSession } from '@/services/authSession';
import { getAuthMode } from '@/services/cognitoConfig';

vi.mock('aws-amplify', () => ({
  Amplify: {
    configure: vi.fn(),
  },
}));

vi.mock('aws-amplify/auth', () => ({
  signIn: vi.fn(),
  signUp: vi.fn(),
  confirmSignUp: vi.fn(),
  signOut: vi.fn(),
  fetchAuthSession: vi.fn(),
}));

describe('Cognito frontend auth integration', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubEnv('VITE_AWS_REGION', 'us-east-1');
    vi.stubEnv('VITE_COGNITO_USER_POOL_ID', 'us-east-1_TestPool1');
    vi.stubEnv('VITE_COGNITO_USER_POOL_CLIENT_ID', 'test-client-123');
    vi.mocked(amplifyAuth.fetchAuthSession).mockResolvedValue({
      tokens: undefined,
    } as never);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('activates cognito auth mode and attaches Bearer JWT on apiClient requests', async () => {
    expect(getAuthMode()).toBe('cognito');
    vi.mocked(amplifyAuth.fetchAuthSession).mockResolvedValue({
      tokens: {
        accessToken: {
          toString: () => 'mock.cognito.jwt.access.token',
        },
      },
    } as never);

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    );

    await apiClient.get('/families');

    expect(Amplify.configure).toHaveBeenCalledWith({
      Auth: {
        Cognito: {
          userPoolId: 'us-east-1_TestPool1',
          userPoolClientId: 'test-client-123',
        },
      },
    });
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(/\/families$/),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer mock.cognito.jwt.access.token',
        }),
      })
    );
  });

  it('supports Cognito sign-up, confirmation, and sign-in on LoginPage', async () => {
    vi.mocked(amplifyAuth.signUp).mockResolvedValue({
      isSignUpComplete: false,
      nextStep: { signUpStep: 'CONFIRM_SIGN_UP' },
    } as never);
    vi.mocked(amplifyAuth.confirmSignUp).mockResolvedValue({
      isSignUpComplete: true,
      nextStep: { signUpStep: 'DONE' },
    } as never);
    vi.mocked(amplifyAuth.signIn).mockResolvedValue({
      isSignedIn: true,
      nextStep: { signInStep: 'DONE' },
    } as never);

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<div>Cookbook Home</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('Amazon Cognito Authentication')).toBeInTheDocument();
    const user = userEvent.setup();

    // Sign Up flow
    await user.click(screen.getByRole('button', { name: 'Sign Up' }));
    await user.type(screen.getByLabelText('Full name'), 'Priya Mehta');
    await user.type(screen.getByLabelText('Email address'), 'priya@example.com');
    await user.type(screen.getByLabelText('Password'), 'WarmCookbook#2026');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    await waitFor(() => {
      expect(amplifyAuth.signUp).toHaveBeenCalledWith({
        username: 'priya@example.com',
        password: 'WarmCookbook#2026',
        options: {
          userAttributes: {
            email: 'priya@example.com',
            name: 'Priya Mehta',
          },
        },
      });
    });

    // Confirmation flow
    expect(await screen.findByLabelText('Verification code')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Verification code'), '123456');
    await user.click(screen.getByRole('button', { name: 'Confirm Email Code' }));

    await waitFor(() => {
      expect(amplifyAuth.confirmSignUp).toHaveBeenCalledWith({
        username: 'priya@example.com',
        confirmationCode: '123456',
      });
    });

    // Sign In flow
    expect(await screen.findByLabelText('Password')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Password'), 'WarmCookbook#2026');
    await user.click(screen.getByRole('button', { name: 'Sign In with Cognito' }));

    expect(await screen.findByText('Cookbook Home')).toBeInTheDocument();
  });

  it('restores active Cognito session in ProtectedRoute and redirects when unauthenticated or signed out', async () => {
    vi.mocked(amplifyAuth.fetchAuthSession)
      .mockResolvedValueOnce({ tokens: undefined } as never)
      .mockResolvedValueOnce({
        tokens: {
          accessToken: { toString: () => 'valid.token' },
        },
      } as never);

    const { unmount } = render(
      <MemoryRouter initialEntries={['/cookbook']}>
        <Routes>
          <Route path="/login" element={<div>Login Screen</div>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/cookbook" element={<div>Protected Cookbook</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Login Screen')).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={['/cookbook']}>
        <Routes>
          <Route path="/login" element={<div>Login Screen</div>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/cookbook" element={<div>Protected Cookbook</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Protected Cookbook')).toBeInTheDocument();

    await signOutSession();
    expect(amplifyAuth.signOut).toHaveBeenCalledTimes(1);
  });
});

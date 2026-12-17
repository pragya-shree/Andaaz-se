import { useEffect, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { getAuthMode } from '@/services/cognitoConfig';
import { hasActiveLocalSession, restoreAuthSession } from '@/services/authSession';
import { hasActiveDevSession } from '@/services/devAuth';

export function ProtectedRoute() {
  const location = useLocation();
  const mode = getAuthMode();

  const [checking, setChecking] = useState<boolean>(() => mode === 'cognito');
  const [authenticated, setAuthenticated] = useState<boolean>(() => {
    if (mode === 'local') {
      return hasActiveLocalSession();
    }
    if (mode === 'development') {
      return hasActiveDevSession();
    }
    return false;
  });

  useEffect(() => {
    if (mode !== 'cognito') {
      if (mode === 'local') {
        setAuthenticated(hasActiveLocalSession());
      } else {
        setAuthenticated(mode === 'development' ? hasActiveDevSession() : false);
      }
      setChecking(false);
      return;
    }

    let active = true;
    setChecking(true);
    void restoreAuthSession()
      .then((ok) => {
        if (active) {
          setAuthenticated(ok);
        }
      })
      .finally(() => {
        if (active) {
          setChecking(false);
        }
      });

    return () => {
      active = false;
    };
  }, [mode, location.pathname]);

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ivory text-sm text-espresso">
        <Loader2 className="mr-2.5 h-5 w-5 animate-spin text-terracotta" />
        <span>Verifying session...</span>
      </div>
    );
  }

  if (!authenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  return <Outlet />;
}

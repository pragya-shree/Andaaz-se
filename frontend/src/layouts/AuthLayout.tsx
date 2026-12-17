import { Outlet, Link } from 'react-router-dom';

export function AuthLayout() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-ivory px-4 py-10">
      <Link to="/" className="mb-8 flex items-center gap-3">
        <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-terracotta font-serif text-2xl font-bold text-paper shadow-sm">
          A
        </span>
        <div>
          <span className="block font-serif text-2xl font-semibold leading-tight text-espresso">
            Andaaz Se
          </span>
          <span className="text-xs text-ink/65">Preserving Family Recipes</span>
        </div>
      </Link>
      <div className="w-full max-w-md">
        <Outlet />
      </div>
    </div>
  );
}

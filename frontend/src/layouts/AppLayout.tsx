import { useState } from 'react';
import { NavLink, Outlet, Link, useNavigate } from 'react-router-dom';
import {
  BookOpen,
  Home,
  Menu,
  MessageCircleHeart,
  PlusCircle,
  Settings,
  Users,
  X,
  LogOut,
} from 'lucide-react';
import { signOutSession } from '@/services/authSession';

const primaryNavItems = [
  { label: 'Home', to: '/', icon: Home, end: true },
  { label: 'My Cookbook', to: '/cookbook', icon: BookOpen },
  { label: 'Add Recipe', to: '/add-recipe', icon: PlusCircle },
  { label: 'Family Circle', to: '/family', icon: Users },
  { label: 'Ask Dadi', to: '/ask-dadi', icon: MessageCircleHeart },
  { label: 'Profile & Settings', to: '/profile', icon: Settings },
];

export function AppLayout() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const navigate = useNavigate();

  const handleSignOut = () => {
    void signOutSession().finally(() => {
      setMobileMenuOpen(false);
      navigate('/login', { replace: true });
    });
  };

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
      isActive
        ? 'bg-terracotta text-paper shadow-sm'
        : 'text-espresso/85 hover:bg-ivory-dark hover:text-espresso'
    }`;

  return (
    <div className="min-h-screen bg-ivory text-ink">
      {/* Mobile Header */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-sand/35 bg-paper/95 px-4 py-3 backdrop-blur-sm lg:hidden">
        <Link to="/" className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-terracotta font-serif text-lg font-bold text-paper">
            A
          </span>
          <div>
            <span className="block font-serif text-lg font-semibold leading-none text-espresso">
              Andaaz Se
            </span>
            <span className="text-[11px] text-ink/60">Family Cookbook</span>
          </div>
        </Link>
        <button
          type="button"
          onClick={() => setMobileMenuOpen((prev) => !prev)}
          aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
          className="rounded-xl border border-sand/40 p-2 text-espresso hover:bg-ivory-dark"
        >
          {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Mobile Drawer */}
      {mobileMenuOpen ? (
        <div
          className="fixed inset-0 z-20 bg-ink/30 lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        >
          <nav
            aria-label="Mobile Navigation"
            className="h-full w-72 border-r border-sand/40 bg-paper p-5 pt-20 shadow-soft"
            onClick={(e) => e.stopPropagation()}
          >
            <ul className="space-y-1.5">
              {primaryNavItems.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.end}
                      className={navLinkClass}
                      onClick={() => setMobileMenuOpen(false)}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
            <div className="mt-8 border-t border-sand/30 pt-4">
              <button
                type="button"
                onClick={handleSignOut}
                className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-espresso/80 hover:bg-ivory-dark"
              >
                <LogOut className="h-4 w-4" />
                <span>Sign Out (Dev Session)</span>
              </button>
            </div>
          </nav>
        </div>
      ) : null}

      <div className="mx-auto flex max-w-7xl">
        {/* Desktop Sidebar */}
        <aside className="hidden min-h-screen w-68 shrink-0 flex-col justify-between border-r border-sand/35 bg-paper/80 px-5 py-7 lg:flex">
          <div>
            <Link to="/" className="mb-8 flex items-center gap-3 px-2">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-terracotta font-serif text-xl font-bold text-paper shadow-sm">
                A
              </span>
              <div>
                <span className="block font-serif text-xl font-semibold leading-tight text-espresso">
                  Andaaz Se
                </span>
                <span className="text-xs text-ink/60">Family Recipe Heirloom</span>
              </div>
            </Link>

            <nav aria-label="Main Navigation">
              <ul className="space-y-1.5">
                {primaryNavItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.to}>
                      <NavLink to={item.to} end={item.end} className={navLinkClass}>
                        <Icon className="h-4 w-4 shrink-0" />
                        <span>{item.label}</span>
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </nav>
          </div>

          <div className="space-y-3 border-t border-sand/30 pt-5">
            <div className="rounded-xl bg-ivory p-3.5">
              <p className="font-serif text-sm font-semibold text-espresso">
                Preserving Tradition
              </p>
              <p className="mt-1 text-xs leading-relaxed text-ink/70">
                Every voice note and &ldquo;andaaz se&rdquo; measure kept safely for your family.
              </p>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              className="flex w-full items-center gap-2.5 rounded-xl px-3.5 py-2 text-sm font-medium text-espresso/80 transition-colors hover:bg-ivory-dark hover:text-espresso"
            >
              <LogOut className="h-4 w-4" />
              <span>Sign Out</span>
            </button>
          </div>
        </aside>

        {/* Main Content */}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-8 sm:py-10 lg:px-12">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

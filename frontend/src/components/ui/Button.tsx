import { ButtonHTMLAttributes, ReactNode } from 'react';

type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'ghost';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  children: ReactNode;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary:
    'bg-terracotta text-paper hover:bg-terracotta-dark shadow-sm focus-visible:ring-terracotta',
  secondary:
    'bg-espresso text-paper hover:bg-ink shadow-sm focus-visible:ring-espresso',
  outline:
    'border border-sand bg-paper text-espresso hover:bg-ivory-dark focus-visible:ring-terracotta',
  ghost:
    'text-espresso hover:bg-ivory-dark focus-visible:ring-terracotta',
};

export function Button({
  variant = 'primary',
  className = '',
  type = 'button',
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-ivory disabled:cursor-not-allowed disabled:opacity-50 ${variantClasses[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

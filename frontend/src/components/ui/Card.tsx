import { HTMLAttributes, ReactNode } from 'react';

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
}

export function Card({ children, className = '', ...props }: CardProps) {
  return (
    <div
      className={`rounded-2xl border border-sand/35 bg-paper p-6 shadow-card ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}

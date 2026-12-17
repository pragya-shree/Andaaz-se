import { ReactNode } from 'react';
import { Card } from '@/components/ui/Card';

interface FoundationNoticeProps {
  phaseLabel?: string;
  title: string;
  description: string;
  plannedItems: string[];
  actions?: ReactNode;
}

export function FoundationNotice({
  phaseLabel = 'Phase 1 Route Foundation',
  title,
  description,
  plannedItems,
  actions,
}: FoundationNoticeProps) {
  return (
    <Card className="max-w-3xl">
      <span className="inline-flex items-center rounded-full bg-sage-light px-3 py-1 text-xs font-medium text-sage">
        {phaseLabel}
      </span>
      <h2 className="mt-4 font-serif text-2xl font-semibold text-espresso">{title}</h2>
      <p className="mt-2 text-sm leading-relaxed text-ink/75">{description}</p>
      <ul className="mt-5 space-y-2 border-t border-sand/30 pt-4 text-sm text-ink/80">
        {plannedItems.map((item) => (
          <li key={item} className="flex items-start gap-2.5">
            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-terracotta" />
            <span>{item}</span>
          </li>
        ))}
      </ul>
      {actions ? <div className="mt-6 flex flex-wrap gap-3">{actions}</div> : null}
    </Card>
  );
}

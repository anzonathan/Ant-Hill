import {cn} from '@/lib/utils';

export type DotVariant = 'success' | 'warning' | 'error' | 'accent' | 'neutral';

const COLORS: Record<DotVariant, string> = {
  success: 'bg-[var(--status-completed)]',
  warning: 'bg-[var(--status-pending)]',
  error: 'bg-destructive',
  accent: 'bg-primary',
  neutral: 'bg-muted-foreground/50',
};

/** A small square status light. `label` is the accessible name. */
export function StatusDot({
  variant,
  label,
  isPulsing = false,
  className,
}: {
  variant: DotVariant;
  label: string;
  isPulsing?: boolean;
  className?: string;
}) {
  return (
    <span role="img" aria-label={label} className={cn('relative inline-flex size-2 shrink-0', className)}>
      {isPulsing && (
        <span
          aria-hidden
          className={cn('absolute inset-0 motion-safe:animate-ping opacity-60', COLORS[variant])}
        />
      )}
      <span aria-hidden className={cn('relative size-2 transition-colors duration-300', COLORS[variant])} />
    </span>
  );
}

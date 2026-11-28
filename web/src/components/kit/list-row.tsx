import type {ReactNode} from 'react';

import {cn} from '@/lib/utils';

/** A clickable row inside a section list. */
export function ListRow({
  start,
  title,
  description,
  end,
  isSelected,
  onClick,
}: {
  start?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  end?: ReactNode;
  isSelected?: boolean;
  onClick?: () => void;
}) {
  const body = (
    <>
      {start && <span className="flex size-4 shrink-0 items-center justify-center">{start}</span>}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm">{title}</span>
        {description && (
          <span className="block truncate font-mono text-[11px] text-muted-foreground tabular-nums">
            {description}
          </span>
        )}
      </span>
    </>
  );
  return (
    <li
      className={cn(
        'group flex items-center gap-2 border-l-2 border-transparent px-2 py-1.5 transition-colors',
        onClick && 'hover:bg-accent',
        isSelected && 'border-primary bg-accent/60',
      )}
    >
      {onClick ? (
        <button type="button" onClick={onClick} className="flex min-w-0 flex-1 items-center gap-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {body}
        </button>
      ) : (
        <span className="flex min-w-0 flex-1 items-center gap-2">{body}</span>
      )}
      {end && <span className="flex shrink-0 items-center gap-0.5">{end}</span>}
    </li>
  );
}

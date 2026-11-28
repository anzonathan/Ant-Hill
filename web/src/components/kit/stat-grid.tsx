import type {ReactNode} from 'react';

import {cn} from '@/lib/utils';

/** Compact label/value tiles; replaces a metadata list. */
export function StatGrid({items, className}: {items: [ReactNode, ReactNode][]; className?: string}) {
  return (
    <dl className={cn('grid grid-cols-2 border-t border-l', className)}>
      {items.map(([label, value], i) => (
        <div key={i} className="min-w-0 border-r border-b px-3 py-2">
          <dt className="font-mono text-[10px] tracking-wider text-muted-foreground uppercase">{label}</dt>
          <dd className="mt-0.5 truncate text-sm font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Label/value rows for longer values. */
export function MetaRows({items}: {items: [ReactNode, ReactNode][]}) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
      {items.map(([label, value], i) => (
        <div key={i} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="min-w-0 truncate text-right tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

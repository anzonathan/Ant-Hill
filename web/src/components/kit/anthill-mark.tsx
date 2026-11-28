// Anthill logo, Direction 06 "Modular Colony": three hex modules on a 112-unit grid.
// The body follows the text colour, the action module is Signal Orange, and the eyes
// take the surface behind the mark (override with --logo-eyes).

import type {ComponentProps} from 'react';

import {cn} from '@/lib/utils';

export function AnthillMark({className, ...props}: ComponentProps<'svg'>) {
  return (
    <svg viewBox="0 0 112 112" aria-hidden className={cn('size-6 shrink-0', className)} {...props}>
      <path fill="currentColor" d="M56 4L80 18V46L56 60L32 46V18Z" />
      <path fill="var(--logo-accent, var(--brand-orange))" d="M28 51L52 65V93L28 107L4 93V65Z" />
      <path fill="currentColor" d="M84 51L108 65V93L84 107L60 93V65Z" />
      <path
        fill="var(--logo-eyes, var(--background))"
        d="M44 30a4 4 0 1 0 8 0a4 4 0 1 0-8 0ZM60 30a4 4 0 1 0 8 0a4 4 0 1 0-8 0Z"
      />
    </svg>
  );
}

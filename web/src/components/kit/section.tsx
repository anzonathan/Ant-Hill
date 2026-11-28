import {useState, type ReactNode} from 'react';
import {ChevronDown} from 'lucide-react';

import {Collapsible, CollapsibleContent, CollapsibleTrigger} from '@/components/ui/collapsible';
import {cn} from '@/lib/utils';

/** Mono uppercase label used above every panel section. */
export function SectionTitle({children, className}: {children: ReactNode; className?: string}) {
  return (
    <h3 className={cn('font-mono text-[11px] font-medium tracking-wider text-muted-foreground uppercase', className)}>
      {children}
    </h3>
  );
}

export function Section({
  title,
  action,
  children,
  className,
}: {
  title: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn('flex flex-col gap-3', className)}>
      <div className="flex min-h-6 items-center justify-between gap-2">
        <SectionTitle>{title}</SectionTitle>
        {action}
      </div>
      {children}
    </section>
  );
}

function readOpen(id: string, fallback: boolean) {
  try {
    const v = localStorage.getItem(`anthill.section.${id}`);
    return v === null ? fallback : v === '1';
  } catch {
    return fallback;
  }
}

/** A section that folds away; remembers whether it was open. */
export function FoldSection({
  id,
  title,
  meta,
  defaultOpen = true,
  children,
}: {
  id: string;
  title: ReactNode;
  meta?: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(() => readOpen(id, defaultOpen));
  const change = (next: boolean) => {
    setOpen(next);
    try {
      localStorage.setItem(`anthill.section.${id}`, next ? '1' : '0');
    } catch {
      /* storage unavailable */
    }
  };
  return (
    <Collapsible open={open} onOpenChange={change} className="border-t">
      <CollapsibleTrigger className="group flex w-full items-center justify-between gap-2 py-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className="flex items-center gap-2">
          <SectionTitle className="group-hover:text-foreground transition-colors">{title}</SectionTitle>
          {meta && <span className="font-mono text-[11px] text-muted-foreground tabular-nums">{meta}</span>}
        </span>
        <ChevronDown className="size-4 text-muted-foreground transition-transform duration-200 group-data-[state=open]:rotate-180" />
      </CollapsibleTrigger>
      <CollapsibleContent className="overflow-hidden data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down">
        <div className="flex flex-col gap-3 pb-4">{children}</div>
      </CollapsibleContent>
    </Collapsible>
  );
}

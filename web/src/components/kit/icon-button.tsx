import type {ComponentProps, ReactNode} from 'react';

import {Button} from '@/components/ui/button';
import {Tooltip, TooltipContent, TooltipTrigger} from '@/components/ui/tooltip';

/** Icon-only button with an accessible label and a tooltip. */
export function IconButton({
  label,
  tooltip,
  children,
  variant = 'ghost',
  size = 'icon-sm',
  ...props
}: Omit<ComponentProps<typeof Button>, 'children'> & {
  label: string;
  tooltip?: string;
  children: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button aria-label={label} variant={variant} size={size} {...props}>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{tooltip ?? label}</TooltipContent>
    </Tooltip>
  );
}

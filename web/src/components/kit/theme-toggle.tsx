import {Monitor, Moon, Sun} from 'lucide-react';
import {useTheme} from 'next-themes';

import {IconButton} from './icon-button';

const NEXT = {system: 'light', light: 'dark', dark: 'system'} as const;

/** Cycles light → dark → system. */
export function ThemeToggle() {
  const {theme = 'system', setTheme} = useTheme();
  const current = (theme in NEXT ? theme : 'system') as keyof typeof NEXT;
  const Icon = current === 'light' ? Sun : current === 'dark' ? Moon : Monitor;
  return (
    <IconButton label={`Theme: ${current}`} tooltip={`Theme: ${current} (click to change)`} onClick={() => setTheme(NEXT[current])}>
      <Icon />
    </IconButton>
  );
}

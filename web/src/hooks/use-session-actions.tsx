// Session actions with busy state, toasts, and a confirm step before losing unsaved work.

import {useState} from 'react';
import {toast} from 'sonner';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';

import {sessionAction, type SessionAction} from '../api';
import type {SessionView} from '../types';

type Confirm = {title: string; description: string; actionLabel: string; run: () => Promise<void>};

export function useSessionActions(session: SessionView | null) {
  const [busy, setBusy] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);

  /** Sends a session action; `key` marks which control shows a spinner. Quiet actions skip the success toast. */
  const act = async (
    action: SessionAction,
    body: Record<string, unknown> = {},
    {key = action, quiet = false}: {key?: string; quiet?: boolean} = {},
  ) => {
    setBusy(key);
    try {
      const reply = await sessionAction(action, body);
      if (!quiet) toast.success(String(reply.response ?? 'Done'));
      return true;
    } catch (err) {
      toast.error((err as Error).message);
      return false;
    } finally {
      setBusy(b => (b === key ? null : b));
    }
  };

  /** Runs `run` now, or after a confirmation when unsaved changes would be lost. */
  const guarded = (title: string, actionLabel: string, run: () => Promise<void>) => {
    if (session?.is_dirty) {
      setConfirm({title, description: `"${session.name}" has unsaved changes. They will be lost.`, actionLabel, run});
    } else {
      void run();
    }
  };

  const confirmDialog = (
    <AlertDialog open={confirm !== null} onOpenChange={open => !open && setConfirm(null)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{confirm?.title}</AlertDialogTitle>
          <AlertDialogDescription>{confirm?.description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            className="bg-destructive text-white hover:bg-destructive/90"
            onClick={() => {
              const run = confirm?.run;
              setConfirm(null);
              if (run) void run();
            }}
          >
            {confirm?.actionLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );

  return {act, busy, guarded, confirmDialog};
}

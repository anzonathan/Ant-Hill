import {useId, useRef, useState, type ReactNode} from 'react';
import {Loader2, Upload} from 'lucide-react';

import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Label} from '@/components/ui/label';
import {cn} from '@/lib/utils';

export function Field({
  label,
  htmlFor,
  description,
  children,
  className,
}: {
  label: ReactNode;
  htmlFor?: string;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <Label htmlFor={htmlFor} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
      {description && <p className="text-xs text-muted-foreground">{description}</p>}
    </div>
  );
}

/** Number input that keeps a free-typing draft and clamps on blur / Enter. */
export function NumberField({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  isInteger = false,
  isDisabled = false,
  description,
  className,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  step?: number;
  isInteger?: boolean;
  isDisabled?: boolean;
  description?: ReactNode;
  className?: string;
}) {
  const id = useId();
  const [draft, setDraft] = useState<string | null>(null);
  const commit = (raw: string) => {
    let n = Number(raw);
    if (!Number.isFinite(n)) n = value;
    if (isInteger) n = Math.round(n);
    if (min !== undefined) n = Math.max(min, n);
    if (max !== undefined) n = Math.min(max, n);
    setDraft(null);
    if (n !== value) onChange(n);
  };
  return (
    <Field label={label} htmlFor={id} description={description} className={className}>
      <Input
        id={id}
        type="number"
        inputMode={isInteger ? 'numeric' : 'decimal'}
        className="h-8 tabular-nums"
        value={draft ?? String(value)}
        min={min}
        max={max}
        step={step}
        disabled={isDisabled}
        onChange={e => setDraft(e.target.value)}
        onBlur={e => commit(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter') commit((e.target as HTMLInputElement).value);
        }}
      />
    </Field>
  );
}

/** Button that opens a file picker. */
export function FileButton({
  label,
  accept,
  isMultiple = false,
  isBusy = false,
  disabled,
  onFiles,
  className,
}: {
  label: string;
  accept?: string;
  isMultiple?: boolean;
  isBusy?: boolean;
  disabled?: boolean;
  onFiles: (files: File[]) => void;
  className?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={ref}
        type="file"
        hidden
        accept={accept}
        multiple={isMultiple}
        onChange={e => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = '';
          if (files.length) onFiles(files);
        }}
      />
      <Button
        type="button"
        variant="outline"
        size="sm"
        className={cn('justify-start', className)}
        disabled={disabled || isBusy}
        onClick={() => ref.current?.click()}
      >
        {isBusy ? <Loader2 className="animate-spin" /> : <Upload />}
        {label}
      </Button>
    </>
  );
}

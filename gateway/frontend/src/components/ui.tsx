// SPDX-License-Identifier: MIT
// Shared building blocks: cards, chips, toggles, buttons that respect the viewer role, dialogs, toasts.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode, type ButtonHTMLAttributes } from 'react';
import { createPortal } from 'react-dom';
import { cls } from '../lib/format';
import { useT, usePrefs } from '../lib/prefs';
import { errorText } from '../lib/errors';
import { useAuth } from '../lib/auth';
import { Icon } from './Icon';
import type { Key } from '../i18n/en';

export type Tone = 'ok' | 'warn' | 'bad' | 'info' | 'sim' | 'idle' | 'accent' | 'muted';

const TONE: Record<Tone, string> = {
  ok: 'text-ok border-ok/40 bg-ok/10', warn: 'text-warn border-warn/45 bg-warn/10', bad: 'text-bad border-bad/45 bg-bad/10',
  info: 'text-info border-info/40 bg-info/10', sim: 'text-sim border-sim/50 bg-sim/15', idle: 'text-muted border-line bg-raised',
  accent: 'text-accent border-accent/45 bg-accent/10', muted: 'text-muted border-line bg-transparent',
};
export const TEXT: Record<Tone, string> = { ok: 'text-ok', warn: 'text-warn', bad: 'text-bad', info: 'text-info',
  sim: 'text-sim', idle: 'text-muted', accent: 'text-accent', muted: 'text-muted' };
export const DOT: Record<Tone, string> = { ok: 'bg-ok', warn: 'bg-warn', bad: 'bg-bad', info: 'bg-info', sim: 'bg-sim',
  idle: 'bg-idle', accent: 'bg-accent', muted: 'bg-faint' };

export function Chip({ tone = 'idle', children, className, title, dot }: { tone?: Tone; children: ReactNode; className?: string;
  title?: string; dot?: boolean }) {
  return (
    <span title={title} className={cls('inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-px text-[11px] font-semibold leading-4', TONE[tone], className)}>
      {dot && <span className={cls('h-1.5 w-1.5 rounded-full', DOT[tone])} />}
      {children}
    </span>
  );
}

export function Dot({ tone, pulse, className }: { tone: Tone; pulse?: boolean; className?: string }) {
  return <span className={cls('inline-block h-2 w-2 shrink-0 rounded-full', DOT[tone], pulse && 'blink', className)} />;
}

export function SimBadge({ small }: { small?: boolean }) {
  const t = useT();
  return <Chip tone="sim" className={small ? '' : 'uppercase tracking-wider'} title={t('sim.badgeTitle')}>{small ? t('sim.short') : t('sim.badge')}</Chip>;
}

export function Card({ title, actions, children, className, bodyClass, id }: { title?: ReactNode; actions?: ReactNode;
  children: ReactNode; className?: string; bodyClass?: string; id?: string }) {
  return (
    <section className={cls('card flex flex-col', className)} id={id}>
      {(title || actions) && (
        <header className="card-h">
          <h2 className="min-w-0 flex-1 truncate">{title}</h2>
          {actions && <div className="flex shrink-0 items-center gap-1.5 normal-case tracking-normal">{actions}</div>}
        </header>
      )}
      <div className={cls('min-w-0 flex-1 px-3 pb-3', bodyClass)}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end gap-x-4 gap-y-2">
      <div className="min-w-0 flex-1">
        <h1 className="text-lg font-semibold leading-tight text-fg">{title}</h1>
        {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-4 text-center text-[13px] text-faint">{children}</p>;
}

export function ErrorNote({ error }: { error: { detail?: string; code?: string; message?: string } | null | undefined }) {
  const { t, lang, level } = usePrefs();
  if (!error) return null;
  return <p role="alert" className="rounded border border-bad/40 bg-bad/10 px-2.5 py-1.5 text-[13px] text-bad">{t('err.load')}: <bdi>{errorText(t, lang, level, error)}</bdi></p>;
}

export function Loading() {
  const t = useT();
  return <p className="py-4 text-center text-[13px] text-faint">{t('c.loading')}</p>;
}

/** Monospace left-to-right island for callsigns, frequencies, numbers inside RTL text. */
export function Ltr({ children, className }: { children: ReactNode; className?: string }) {
  return <bdi dir="ltr" className={cls('num', className)}>{children}</bdi>;
}

export function Toggle({ checked, onChange, label, disabled, title, id }: { checked: boolean; onChange: (v: boolean) => void;
  label?: ReactNode; disabled?: boolean; title?: string; id?: string }) {
  return (
    <label className={cls('inline-flex select-none items-center gap-2', disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer')} title={title}>
      <button type="button" role="switch" aria-checked={checked} disabled={disabled} id={id}
        onClick={() => onChange(!checked)}
        className={cls('relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors',
          checked ? 'border-accent/70 bg-accent/30' : 'border-line bg-panel2')}>
        <span className={cls('absolute h-3.5 w-3.5 rounded-full transition-all', checked ? 'bg-accent start-[18px]' : 'bg-faint start-[2px]')} />
      </button>
      {label && <span className="text-[13px]">{label}</span>}
    </label>
  );
}

/** A button for an admin action. A viewer sees it disabled with the reason as a tooltip. */
export function ActionButton({ adminOnly = true, className, title, disabled, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { adminOnly?: boolean }) {
  const { isAdmin } = useAuth();
  const t = useT();
  const blocked = adminOnly && !isAdmin;
  return (
    <button type="button" {...rest} disabled={disabled || blocked} title={blocked ? t('auth.adminOnly') : title}
      className={cls('btn', className)} aria-disabled={disabled || blocked}>
      {children}
    </button>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode;
  children: ReactNode; wide?: boolean }) {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', k);
    ref.current?.querySelector<HTMLElement>('button, input, textarea, select')?.focus();
    return () => window.removeEventListener('keydown', k);
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-[2000] flex items-end justify-center bg-black/60 sm:items-center" onClick={onClose}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : undefined}
        className={cls('card max-h-[90vh] w-full overflow-auto shadow-2xl sm:mx-4', wide ? 'sm:max-w-2xl' : 'sm:max-w-md')}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <h2 className="flex-1 text-[15px] font-semibold">{title}</h2>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label={t('c.close')}><Icon name="x" size={16} /></button>
        </div>
        <div className="p-4">{children}</div>
      </div>
    </div>, document.body);
}

export function Confirm({ open, title, body, confirmLabel, danger, onConfirm, onCancel }: { open: boolean; title: ReactNode;
  body: ReactNode; confirmLabel: string; danger?: boolean; onConfirm: () => void; onCancel: () => void }) {
  const t = useT();
  return (
    <Modal open={open} onClose={onCancel} title={title}>
      <div className="space-y-3 text-[13px] leading-relaxed">{body}</div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onCancel}>{t('c.cancel')}</button>
        <button className={cls('btn', danger ? 'btn-danger' : 'btn-primary')} onClick={onConfirm} data-testid="confirm-ok">{confirmLabel}</button>
      </div>
    </Modal>
  );
}

// ---- toasts ---------------------------------------------------------------------------------------------------------
interface Toast { id: number; tone: Tone; text: string }
const ToastCtx = createContext<(tone: Tone, text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((tone: Tone, text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { id, tone, text }]);
    window.setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), tone === 'bad' ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-20 z-[3000] flex flex-col items-center gap-2 px-3 md:bottom-4" aria-live="polite">
        {items.map((i) => (
          <div key={i.id} className={cls('pointer-events-auto max-w-md rounded-md border px-3 py-2 text-[13px] shadow-lg backdrop-blur', TONE[i.tone], 'bg-panel/95')}>
            <bdi>{i.text}</bdi>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Run an API action with a success/failure toast. */
export function useAction() {
  const toast = useToast();
  const { t, lang, level } = usePrefs();
  return useCallback(async <T,>(fn: () => Promise<T>, ok?: Key): Promise<T | undefined> => {
    try {
      const r = await fn();
      if (ok) toast('ok', t(ok));
      return r;
    } catch (e) {
      const err = e as { detail?: string; code?: string; message?: string };
      toast('bad', `${t('err.action')}: ${errorText(t, lang, level, err)}`);
      return undefined;
    }
  }, [toast, t, lang, level]);
}

export function Stat({ label, value, sub, tone }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: Tone }) {
  return (
    <div className="min-w-0">
      <div className="truncate text-[11px] text-muted">{label}</div>
      <div className={cls('num truncate text-[17px] font-semibold leading-6', tone && TEXT[tone])}><bdi>{value}</bdi></div>
      {sub && <div className="truncate text-[11px] text-faint">{sub}</div>}
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T;
  options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; label?: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex overflow-hidden rounded-md border border-line">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cls('px-2.5 py-1 text-xs font-medium border-e border-line last:border-e-0',
            value === o.value ? 'bg-accent/20 text-accent' : 'bg-panel2 text-muted hover:text-fg')}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

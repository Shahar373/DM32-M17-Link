// SPDX-License-Identifier: MIT
// Message / voice state as the API gives it. TRANSMITTED means "sent on air, no receipt": never "delivered".
import { Chip, type Tone } from './ui';
import { useT } from '../lib/prefs';
import type { Key } from '../i18n/en';

const TONES: Record<string, Tone> = {
  CREATED: 'idle', CONVERTING: 'info', QUEUED: 'info', TRANSMITTING: 'accent', TRANSMITTED: 'accent', ACKNOWLEDGED: 'ok',
  FAILED: 'bad', EXPIRED: 'warn', CANCELLED: 'idle', DELIVERY_UNKNOWN: 'warn', RECEIVED: 'ok',
  SENT: 'ok', PENDING: 'info', UNCERTAIN: 'warn', DISMISSED: 'idle',
};

export function stateTone(s: string): Tone { return TONES[s] ?? 'idle'; }

export function StateChip({ state, held }: { state: string; held?: boolean }) {
  const t = useT();
  const k = `state.${state}` as Key;
  const label = t(k) === k ? state : t(k);
  return (
    <span className="inline-flex items-center gap-1" data-state={state}>
      <Chip tone={stateTone(state)} title={state} className={state === 'TRANSMITTING' ? 'blink' : ''}>{label}</Chip>
      {held && <Chip tone="warn">{t('msg.held')}</Chip>}
    </span>
  );
}

export function OriginBadge({ origin }: { origin: string }) {
  const t = useT();
  const k = `origin.${origin}` as Key;
  const tone: Tone = origin === 'telegram' ? 'info' : origin === 'web' ? 'accent' : origin === 'radio' ? 'ok' : 'idle';
  return <Chip tone={tone} className="font-medium" title={t('msg.origin')}>{t(k) === k ? origin : t(k)}</Chip>;
}

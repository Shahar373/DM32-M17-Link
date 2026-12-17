// SPDX-License-Identifier: MIT
// After a restart the gateway holds queued items instead of transmitting them by surprise; the operator releases them.
import { api } from '../api/client';
import { live, useLive } from '../api/live';
import { useT } from '../lib/prefs';
import { ActionButton, useAction } from './ui';
import { Icon } from './Icon';

export function HeldBanner() {
  const t = useT();
  const { status } = useLive();
  const run = useAction();
  const held = status?.queue.held ?? 0;
  if (!held) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-warn/40 bg-warn/10 px-3 py-2 text-[13px] text-warn md:px-5" role="status" data-testid="held-banner">
      <Icon name="alert" size={16} />
      <span className="min-w-0 flex-1">{t('held.text', { n: held })}</span>
      <ActionButton className="btn-sm btn-warn" onClick={() => run(async () => { await api.post('/messages/release'); live.refreshStatus(); }, 'held.released')}>
        {t('held.release')}
      </ActionButton>
    </div>
  );
}

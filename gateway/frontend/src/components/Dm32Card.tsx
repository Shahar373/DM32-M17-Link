// SPDX-License-Identifier: MIT
// DM32 management section (Radio page): what the Gateway KNOWS about the connected DM32 (GET /radio/dm32), display only.
// A feature is shown as supported only when the radio reported it; every unsupported one says why. Nothing here writes to the radio.
import { useResource } from '../api/live';
import { usePrefs } from '../lib/prefs';
import { fmtAgo } from '../lib/format';
import { Card, Chip, Dot, Empty, ErrorNote, Ltr, type Tone } from './ui';

type Rec = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export function Dm32Card() {
  const { t } = usePrefs();
  const r = useResource<Rec>('/radio/dm32', { events: ['radio.', 'status'], debounce: 800, interval: 5000 });
  const d = r.data;
  if (!d) return <Card title={t('dm32.title')} id="dm32"><Empty>{r.error ? <ErrorNote error={r.error} /> : t('c.loading')}</Empty></Card>;
  const sel = d.selected === true;
  const ser: Rec = d.serial ?? {};
  const id: Rec = d.identity ?? {};
  const caps: Rec[] = d.capabilities ?? [];
  const feats: Rec[] = d.features ?? [];
  const val: Rec | undefined = d.validation;
  const ch: Rec = d.channel ?? {};
  const au: Rec = d.authorization ?? {};
  const cn: Rec = d.connection ?? {};
  const tone: Tone = !sel ? 'muted' : ser.connected ? (d.simulated ? 'warn' : 'ok') : 'bad';
  return (
    <Card title={t('dm32.title')} id="dm32">
      <div className="space-y-3" data-testid="dm32-card">
        <div className="flex flex-wrap items-center gap-2 text-[15px] font-semibold">
          <Dot tone={tone} />
          <span data-testid="dm32-selected">{sel ? t('dm32.selected') : t('dm32.notSelected')}</span>
          {sel && <Chip tone={ser.connected ? 'ok' : 'bad'}><span data-testid="dm32-conn">{ser.connected ? t('dm32.connected') : t('dm32.disconnected')}</span></Chip>}
          {d.simulated && <span data-testid="dm32-sim"><Chip tone="warn">{t('dm32.simulated')}</Chip></span>}
        </div>
        {!sel && <p className="text-[12px] text-muted" data-testid="dm32-note">{t('dm32.notSelectedNote')} <Ltr>{String(d.backend ?? '')}</Ltr></p>}
        {sel && (
          <dl className="kv">
            <dt>{t('dm32.identity')}</dt><dd data-testid="dm32-identity">{id.model ? <Ltr>{String(id.model)}</Ltr> : '—'}{id.own_callsign && <span className="ms-1"><Ltr>{String(id.own_callsign)}</Ltr></span>}</dd>
            <dt>{t('dm32.firmware')}</dt><dd data-testid="dm32-firmware"><Ltr>{id.firmware ? `${id.firmware}${id.profile ? ` / ${id.profile}` : ''}` : '—'}</Ltr></dd>
            <dt>{t('dm32.role')}</dt><dd data-testid="dm32-role"><Ltr>{String(d.role?.declared ?? 'none')}</Ltr><span className="ms-1 text-faint">{d.role?.note}</span></dd>
            <dt>{t('dm32.serial')}</dt><dd data-testid="dm32-serial"><Ltr>{`${ser.port} @ ${ser.baudrate}`}</Ltr><span className="ms-1 text-faint">({String(ser.state)})</span></dd>
            <dt>{t('dm32.kiss')}</dt><dd><Ltr>{d.kiss?.protocol_version != null ? `v${d.kiss.protocol_version}, ext ${d.kiss.status_ext}` : '—'}</Ltr></dd>
            <dt>{t('dm32.channel')}</dt><dd data-testid="dm32-channel">{ch.reported ? <><Dot tone={ch.busy ? 'bad' : 'ok'} /> <Ltr>{String(ch.state ?? (ch.busy ? 'BUSY' : 'IDLE'))}</Ltr></> : <span className="text-warn">{t('dm32.channelUnknown')}</span>}</dd>
            <dt>{t('dm32.auth')}</dt><dd data-testid="dm32-auth">{au.armed ? <Chip tone="ok">{t('dm32.armed')}</Chip> : <Chip tone="warn">{t('dm32.notArmed')}</Chip>}{au.reason && <span className="ms-1 text-faint">{String(au.reason)}</span>}{au.tx_inhibit && <Chip tone="bad" className="ms-1">{t('dm32.inhibited')}</Chip>}</dd>
            <dt>{t('dm32.lastComm')}</dt><dd data-testid="dm32-last">{d.last_communication?.age_s != null ? fmtAgo(Date.now() / 1000 - d.last_communication.age_s, t) : '—'}</dd>
            <dt>{t('dm32.counters')}</dt><dd data-testid="dm32-counters"><Ltr>{Object.entries(d.counters ?? {}).filter(([, v]) => v != null).map(([k, v]) => `${k}=${v}`).join('  ') || '—'}</Ltr></dd>
            <dt>{t('dm32.disconnect')}</dt><dd data-testid="dm32-disconnect">{cn.disconnect_reason ? String(cn.disconnect_reason) : '—'}</dd>
            <dt>{t('dm32.reconnect')}</dt><dd data-testid="dm32-reconnect">{String(cn.reconnect ?? '')} <span className="text-faint">({t('dm32.reconnects')} <Ltr>{String(cn.reconnects ?? 0)}</Ltr>)</span></dd>
          </dl>
        )}
        {sel && (
          <div data-testid="dm32-caps">
            <h3 className="mb-1 text-xs font-semibold text-muted">{t('dm32.capabilities')}</h3>
            <div className="flex flex-wrap gap-1">
              {caps.map((c) => <Chip key={c.bit} tone={c.reported ? 'ok' : 'muted'}><Ltr>{`${c.name}${c.reported ? '' : ' ✗'}`}</Ltr></Chip>)}
            </div>
          </div>
        )}
        {sel && (
          <div data-testid="dm32-features">
            <h3 className="mb-1 text-xs font-semibold text-muted">{t('dm32.features')}</h3>
            <ul className="space-y-1 text-[13px]">
              {feats.map((f) => (
                <li key={f.key} data-testid={`dm32-feature-${f.key}`} data-supported={f.supported ? '1' : '0'} className="flex flex-wrap items-baseline gap-2">
                  <Dot tone={f.supported ? 'ok' : 'muted'} />
                  <span className="font-medium">{t(`dm32.f.${f.key}` as never)}</span>
                  <Chip tone={f.supported ? 'ok' : 'warn'}>{f.supported ? t('dm32.supported') : t('dm32.unsupported')}</Chip>
                  {f.reason && <span className="text-faint">{String(f.reason)}</span>}
                </li>))}
            </ul>
          </div>
        )}
        {val && (
          <div data-testid="dm32-validation">
            <h3 className="mb-1 text-xs font-semibold text-muted">{t('dm32.validation')} <Chip tone={val.ok ? 'ok' : 'warn'}>{val.ok ? t('dm32.valid') : t('dm32.invalid')}</Chip></h3>
            <ul className="space-y-0.5 text-[13px]">
              {(val.checks as Rec[]).map((c) => <li key={c.check}><Dot tone={c.ok ? 'ok' : 'bad'} /> <Ltr>{c.check}</Ltr>: <span className="text-muted">{String(c.detail)}</span></li>)}
            </ul>
            <p className="mt-1 text-[12px] text-faint">{String(val.note ?? '')}</p>
          </div>
        )}
      </div>
    </Card>
  );
}

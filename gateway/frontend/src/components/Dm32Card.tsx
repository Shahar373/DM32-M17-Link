// SPDX-License-Identifier: MIT
// DM32 management section (Radio page): what the Gateway KNOWS about the connected DM32 (GET /radio/dm32), display only.
// A feature is shown as supported only when the radio reported it; every unsupported one says why. Nothing here writes to the radio.
import { api } from '../api/client';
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
  const st: Rec = d.state ?? {};
  const dev: Rec = d.device ?? {};
  const rec: Rec | null = dev.record ?? null;
  const rel: Rec = d.reliable ?? {};
  const act = (action: string, value?: unknown) => { void api.post('/radio/dm32/sim', { action, value }).then(() => r.reload?.()); };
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
        {sel && st.link && (
          <div className="flex flex-wrap items-center gap-2" data-testid="dm32-state" data-link={st.link} data-role={st.role}>
            <Chip tone={st.link === 'healthy' ? 'ok' : st.link === 'disconnected' || st.link === 'unsupported_firmware' ? 'bad' : 'warn'}>{t(`dm32.state.${st.link}` as never)}</Chip>
            <Chip tone={st.role === 'UNKNOWN' ? 'muted' : 'ok'}><span data-testid="dm32-device-role">{t(`dm32.roleName.${String(st.role).replace(/[^A-Z]/g, '')}` as never)}</span></Chip>
            {st.why && <span className="text-[12px] text-faint" data-testid="dm32-state-why">{String(st.why)}</span>}
          </div>
        )}
        {!sel && <p className="text-[12px] text-muted" data-testid="dm32-note">{t('dm32.notSelectedNote')} <Ltr>{String(d.backend ?? '')}</Ltr></p>}
        {sel && (
          <dl className="kv">
            <dt>{t('dm32.identity')}</dt><dd data-testid="dm32-identity">{id.model ? <Ltr>{String(id.model)}</Ltr> : '—'}{id.own_callsign && <span className="ms-1"><Ltr>{String(id.own_callsign)}</Ltr></span>}</dd>
            <dt>{t('dm32.firmware')}</dt><dd data-testid="dm32-firmware"><Ltr>{id.firmware ? `${id.firmware}${id.profile ? ` / ${id.profile}` : ''}` : '—'}</Ltr></dd>
            <dt>{t('dm32.role')}</dt><dd data-testid="dm32-role">{d.role?.selected_on_radio ? <Ltr>{String(d.role.selected_on_radio)}</Ltr> : <span className="text-faint">{t('dm32.roleNotReported')}</span>}<span className="ms-1 text-faint">· {t('dm32.declared')} <Ltr>{String(d.role?.declared ?? 'none')}</Ltr></span></dd>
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
        {sel && (
          <div data-testid="dm32-device" data-fresh={dev.fresh ? '1' : '0'}>
            <h3 className="mb-1 text-xs font-semibold text-muted">{t('dm32.deviceRecord')} <Chip tone={dev.fresh ? 'ok' : 'warn'}>{dev.supported ? (dev.fresh ? t('dm32.fresh') : t('dm32.staleRec')) : t('dm32.unsupported')}</Chip></h3>
            {!dev.supported && <p className="text-[12px] text-faint" data-testid="dm32-device-unsupported">{t('dm32.noDeviceStatus')}</p>}
            {dev.error && <p className="text-[12px] text-warn" data-testid="dm32-device-error">{String(dev.error)}</p>}
            {rec && (
              <dl className="kv" data-testid="dm32-device-record">
                {([['role', rec.role], ['authorization', rec.authorization], ['session', rec.session], ['channel', rec.channel], ['tx_inhibit', rec.tx_inhibit],
                  ['host_role_declared', rec.host_role_declared], ['ack_owner', rec.ack_owner], ['link', rec.link],
                  ['link_why', Array.isArray(rec.link_why) ? rec.link_why.join(', ') || null : rec.link_why], ['host_role_lost', rec.host_role_lost],
                  ['role_switches', rec.role_switches], ['rights_dropped', rec.rights_dropped],
                  ['record_bytes', rec.record_bytes],
                  ['host_packet', rec.last_host_packet ? `#${rec.last_host_packet.vd_id ?? '—'}: ${rec.last_host_packet.queued ? t('dm32.queuedOnly') : String(rec.last_host_packet.result ?? rec.last_host_packet.result_code)}` : null],
                  ['receipt', rec.last_receipt ? (rec.last_receipt.heard ? `#${rec.last_receipt.acked_id}: ${rec.last_receipt.result ?? rec.last_receipt.result_code}${rec.last_receipt.age_ms != null ? ` (${rec.last_receipt.age_ms} ms)` : ''}` : t('dm32.noReceipt')) : null],
                  ['identity_check', dev.identity_check?.agree == null ? null : dev.identity_check.agree ? t('dm32.idAgree') : t('dm32.idDisagree')]] as [string, unknown][]).map(([k, v]) => (
                  <><dt key={`k${k}`}>{t(`dm32.rec.${k}` as never)}</dt><dd key={`v${k}`} data-testid={`dm32-rec-${k}`} data-unknown={v == null ? '1' : '0'}>{v == null ? <span className="text-faint">{t('dm32.unknown')}</span> : <Ltr>{String(v)}</Ltr>}</dd></>))}
              </dl>
            )}
          </div>
        )}
        {sel && rel.requirements && (
          <div data-testid="dm32-reliable" data-owner={rel.owner}>
            <h3 className="mb-1 text-xs font-semibold text-muted">{t('dm32.reliableTitle')} <Chip tone={rel.owner === 'gateway' ? 'ok' : 'muted'}><Ltr>{String(rel.owner)}</Ltr></Chip></h3>
            <p className="text-[12px] text-faint" data-testid="dm32-reliable-reason">{String(rel.reason ?? '')}</p>
            <ul className="mt-1 space-y-0.5 text-[12px]">
              {(rel.requirements as Rec[]).map((q) => <li key={q.key} data-testid={`dm32-req-${q.key}`} data-ok={q.ok ? '1' : '0'}><Dot tone={q.ok ? 'ok' : 'muted'} /> <Ltr>{q.key}</Ltr>{!q.ok && <span className="ms-1 text-faint">{String(q.reason)}</span>}</li>)}
            </ul>
          </div>
        )}
        {sel && d.sim_controls && (
          <div data-testid="dm32-simctl" className="rounded border border-dashed border-warn/60 p-2">
            <h3 className="mb-1 text-xs font-semibold text-warn">{t('dm32.simControls')}</h3>
            <div className="flex flex-wrap gap-1">
              <button className="btn" data-testid="sim-unplug" onClick={() => act('unplug', true)}>{t('dm32.sim.unplug')}</button>
              <button className="btn" data-testid="sim-plug" onClick={() => act('unplug', false)}>{t('dm32.sim.plug')}</button>
              <button className="btn" data-testid="sim-role-0" onClick={() => act('role', 0)}>{t('dm32.sim.handheld')}</button>
              <button className="btn" data-testid="sim-role-1" onClick={() => act('role', 1)}>{t('dm32.sim.gateway')}</button>
              <button className="btn" data-testid="sim-role-2" onClick={() => act('role', 2)}>{t('dm32.sim.pc')}</button>
              <button className="btn" data-testid="sim-mode-incomplete" onClick={() => act('device_mode', 'incomplete')}>{t('dm32.sim.incomplete')}</button>
              <button className="btn" data-testid="sim-mode-ok" onClick={() => act('device_mode', 'ok')}>{t('dm32.sim.complete')}</button>
              <button className="btn" data-testid="sim-host-restart" onClick={() => act('host_restart')}>{t('dm32.sim.hostRestart')}</button>
              <button className="btn" data-testid="sim-fast" onClick={() => act('poll_fast', 0.5)}>{t('dm32.sim.fast')}</button>
            </div>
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

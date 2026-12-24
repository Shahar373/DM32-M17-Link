// SPDX-License-Identifier: MIT
// The CPS inside the gateway web app. Session 4 adds the route and the menu entry (docs/fp31/s2/requests/002).
import { useMemo } from 'react';
import { api, ApiError, request } from '../../api/client';
import { useAuth } from '../../lib/auth';
import { CpsError, type CpsClient } from './client';
import { Cps } from './Cps';

const wrap = <T,>(p: Promise<T>) => p.catch((e) => { throw new CpsError(e instanceof ApiError ? e.code : 'network'); });

export default function GatewayCpsPage() {
  const { isAdmin } = useAuth();
  const client = useMemo<CpsClient>(() => ({
    canEdit: isAdmin,
    get: (p) => wrap(api.get(p)),
    post: (p, b) => wrap(api.post(p, b)),
    text: (p) => wrap(request<Response>('GET', p, undefined, { raw: true }).then((r) => r.text())),
  }), [isAdmin]);
  return <div dir="rtl" lang="he" className="p-3"><Cps client={client} /></div>;
}

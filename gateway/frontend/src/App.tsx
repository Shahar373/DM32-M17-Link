// SPDX-License-Identifier: MIT
import { lazy, Suspense, useEffect } from 'react';
import { Route, Routes } from 'react-router-dom';
import { live } from './api/live';
import { useAuth } from './lib/auth';
import { useT } from './lib/prefs';
import { Layout } from './components/Layout';
import { Login } from './components/Login';
import { Loading } from './components/ui';
import { Dashboard } from './pages/Dashboard';
import { FeatureHost } from './features/FeatureHost';
import { FEATURES } from './features/registry';

const MapPage = lazy(() => import('./pages/MapPage'));
const Messages = lazy(() => import('./pages/Messages'));
const Voice = lazy(() => import('./pages/Voice'));
const DataOnly = lazy(() => import('./pages/DataOnly'));
const HdData = lazy(() => import('./pages/HdData'));
const Radio = lazy(() => import('./pages/Radio'));
const Stations = lazy(() => import('./pages/Stations'));
const StationDetail = lazy(() => import('./pages/StationDetail'));
const TelemetryPage = lazy(() => import('./pages/TelemetryPage'));
const Telegram = lazy(() => import('./pages/Telegram'));
const Network = lazy(() => import('./pages/Network'));
const TelemetryDiagnostics = lazy(() => import('./pages/TelemetryDiagnostics'));
const Diagnostics = lazy(() => import('./pages/Diagnostics'));
const Settings = lazy(() => import('./pages/Settings'));
const Simulator = lazy(() => import('./pages/Simulator'));

export function App() {
  const { state, error, refresh } = useAuth();
  const t = useT();
  useEffect(() => {
    if (state === 'in') live.start();
    else live.stop();
  }, [state]);
  if (state === 'loading') return <Loading />;
  if (state === 'out') return <Login />;
  if (state === 'error') {
    return (
      <div className="flex min-h-full flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="text-sm text-bad">{t('err.unreachable')}</p>
        <p className="text-xs text-faint"><bdi>{error}</bdi></p>
        <button className="btn" onClick={refresh}>{t('c.retry')}</button>
      </div>
    );
  }
  return (
    <Layout>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/telemetry" element={<TelemetryDiagnostics />} />
          <Route path="/map" element={<MapPage />} />
          <Route path="/messages" element={<Messages />} />
          <Route path="/messages/:station" element={<Messages />} />
          <Route path="/voice" element={<Voice />} />
          <Route path="/data" element={<DataOnly />} />
          <Route path="/hddata" element={<HdData />} />
          <Route path="/radio" element={<Radio />} />
          <Route path="/stations" element={<Stations />} />
          <Route path="/stations/:id" element={<StationDetail />} />
          <Route path="/stations/:id/telemetry" element={<TelemetryPage />} />
          <Route path="/telegram" element={<Telegram />} />
          <Route path="/network" element={<Network />} />
          <Route path="/diagnostics" element={<Diagnostics />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/simulator" element={<Simulator />} />
          {FEATURES.flatMap((f) => f.routes.map((r) => <Route key={r.path} path={r.path} element={<FeatureHost key={r.path} feature={f} page={r.component} />} />))}
          <Route path="*" element={<p className="p-6 text-muted">{t('err.notFound')}</p>} />
        </Routes>
      </Suspense>
    </Layout>
  );
}

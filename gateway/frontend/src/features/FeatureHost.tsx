// SPDX-License-Identifier: MIT
// One feature page: not offered when the gateway lacks its server module, and a fault in it stays inside it.
import { Component, Suspense, type ComponentType, type ReactNode } from 'react';
import { Loading } from '../components/ui';
import { useT } from '../lib/prefs';
import { moduleAvailable, useFeatures } from './hooks';
import type { FeatureModule } from './types';

class Boundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(e: Error) { console.error(e); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

export function FeatureHost({ feature, page: Page }: { feature: FeatureModule; page: ComponentType }) {
  const t = useT();
  const { features, loaded } = useFeatures();
  if (feature.requires && !loaded) return <Loading />;
  if (!moduleAvailable(features, feature.requires)) return <p className="p-6 text-muted" role="alert">{t('feat.unavailable')}</p>;
  return (
    <Boundary fallback={<p className="p-6 text-bad" role="alert">{t('feat.failed')}</p>}>
      <Suspense fallback={<Loading />}><Page /></Suspense>
    </Boundary>
  );
}

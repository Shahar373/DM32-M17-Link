// SPDX-License-Identifier: MIT
// The extension boundary of the web application (FP3.1). A feature lives in features/<area>/ with its own types and its
// own text catalog, and its index.ts(x) default-exports a FeatureModule. Nothing else in the application is edited:
// features/registry.ts finds it at build time. A directory that is not there is simply not part of the build.
import type { ComponentType, LazyExoticComponent } from 'react';
import type { IconName } from '../components/Icon';

// shared API shapes and helpers a feature may use
export type { Alert, Role, Status, TxCheck, TxGate, RadioStop } from '../api/types';
export type { IconName };

/** Text of one feature. Hebrew is required: it is what users see (PD-80). Keys are the feature's own. */
export interface Catalog { he: Record<string, string>; en?: Record<string, string> }

export interface FeatureRoute {
  /** `/<id>` or below it, so that a feature never takes another page's address. */
  path: string;
  component: ComponentType | LazyExoticComponent<ComponentType>;
}
export interface FeatureNav { to: string; icon: IconName; label: string; simOnly?: boolean;
  /** Also in the normal (operator) view. Without it the entry is engineering and shows in the advanced view only. */
  normal?: boolean }

export interface FeatureModule {
  /** Lower case, unique; also the folder's name. */
  id: string;
  catalog: Catalog;
  routes: FeatureRoute[];
  nav?: FeatureNav[];
  /** Name of a server module (GET /api/v1/features) without which the feature is not offered. */
  requires?: string;
}

/** GET /api/v1/features. A capability of the radio that is `null` is unknown, never "no" and never "yes". */
export interface Features {
  schema: 'fp31.features'; version: number; contracts: Record<string, number>;
  modules: { name: string; available: boolean; problem: string }[];
  radio: { connected: boolean; why_unknown: string; firmware: string; control_version: number | null; features: Record<string, boolean | null> };
}

/** `fp31.lease` v1: who has the radio's cable (GET /api/v1/radio/lease). */
export interface RadioLease {
  schema: 'fp31.lease'; version: number; available: boolean; why_not: string;
  state: 'gateway' | 'releasing' | 'released' | 'held' | 'returned' | 'expired' | 'resuming' | string;
  generation: number; owner: string; purpose: string; requested_by: string; since: number | null; claim_by: number | null;
  held_by: { owner: string; pid: number | null } | null; key: string | null; port: string | null; lock_dir: string | null; extra_lock_dirs: string[]; problem: string;
}

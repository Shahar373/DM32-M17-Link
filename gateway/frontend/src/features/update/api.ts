// SPDX-License-Identifier: MIT
// The view model the updater publishes (schema fp31.update.view 1). The sentences come from the updater, so Studio and
// this page say the same thing.
import { api } from '../../api/client';

export interface Artifact { sha256: string; confirm: string; name: string; commit: string; label_he: string; reproduced: boolean;
  compatible: boolean; compatibility_he: string; authorized: boolean; no_answer_he: string | null; previous: boolean }
export interface Device { device_id: string; label: string; callsign: string; current_he: string; backup_he: string; has_backup: boolean;
  current: { name: string | null; commit: string | null; seen: string | null };
  recovery_confirm: string | null; saved_confirm: string | null; saved_warning_he: string | null; first_update_he: string | null; working_he: string; unconfirmed_he: string | null }
export interface Line { key: string; label_he: string; state: string; tone: 'ok' | 'bad' | 'warn' | 'none'; text_he: string }
export interface Job { job_id: string; kind_he: string; state_he: string; step_he: string | null; percent: number | null;
  action: string | null; action_he: string | null; running: boolean; can_cancel: boolean; waiting_restart: boolean; waiting_off: boolean; warning_he: string | null;
  error_he: string | null; error_detail: string | null; recovery: string; recovery_he: string;
  success_he: string | null; installed_he: string | null; lines: Line[]; gateway: string | null; gateway_next: string;
  gateway_next_he: string | null; firmware_installed: boolean; sectors_written: number | null }
export interface Status { installed: boolean; online: boolean; schema?: string; device?: Device | null; busy?: boolean;
  tool?: { available: boolean; problem_he: string | null }; artifacts?: Artifact[]; job?: Job | null;
  needs_recovery?: boolean; needs_recovery_he?: string | null; no_way_back_he?: string | null; gateway?: { managed: boolean; held: boolean; text_he: string | null }; can_check?: boolean; can_give_back?: boolean; offer_recovery?: boolean }
export interface Answer { ok: boolean | null; job_id?: string }

export type Kind = 'update' | 'recover' | 'check' | 'identify' | 'config_backup';

export const updateApi = {
  status: () => api.get<Status>('/update/status'),
  authorize: (device_id: string, sha256: string, confirm: string) => api.post<Answer>('/update/authorize', { device_id, sha256, confirm }),
  start: (kind: Kind, device_id: string, sha256?: string, confirm?: string) =>
    api.post<Answer>('/update/jobs', { kind, device_id, sha256: sha256 ?? null, confirm: confirm ?? null }),
  cancel: (job: string) => api.post<Answer>(`/update/jobs/${job}/cancel`),
  giveBack: (device_id: string) => api.post<Answer>('/update/give-back', { device_id }),
  radioOff: (job: string, ok: boolean) => api.post<Answer>(`/update/jobs/${job}/radio-off`, { ok }),
  restarted: (job: string, ok: boolean) => api.post<Answer>(`/update/jobs/${job}/restarted`, { ok }),
};

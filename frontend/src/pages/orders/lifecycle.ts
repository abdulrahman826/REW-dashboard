import type { JobLifecycle, JobOut } from '../../api/types';
import type { Tone } from '../../components/Badge';

export const LIFECYCLE_LABEL: Record<JobLifecycle, string> = {
  legacy: 'Recorded before tracking',
  pending: 'Pending',
  in_progress: 'In progress',
  completed: 'Completed',
  cancelled: 'Cancelled',
};

/** A billed order (legacy or completed) has a final bill; the others owe nothing yet. */
export function isBilled(job: Pick<JobOut, 'lifecycle'>): boolean {
  return job.lifecycle === 'legacy' || job.lifecycle === 'completed';
}

/** Pending and in-progress orders hold advances against the estimate; there is no bill to be paid yet. */
export function isOpenOrder(job: Pick<JobOut, 'lifecycle'>): boolean {
  return job.lifecycle === 'pending' || job.lifecycle === 'in_progress';
}

/** The chip for the Status column: PAID / DUE once billed, the lifecycle step before that. */
export function statusChip(job: Pick<JobOut, 'lifecycle' | 'status'>): { tone: Tone; text: string } {
  if (isBilled(job)) return { tone: job.status === 'PAID' ? 'ok' : 'warn', text: job.status };
  if (job.lifecycle === 'cancelled') return { tone: 'neutral', text: 'CANCELLED' };
  return { tone: 'info', text: job.lifecycle === 'pending' ? 'PENDING' : 'IN PROGRESS' };
}

/** How much more advance an unbilled order can take: its estimate minus what is held (never below 0). */
export function advanceRoomPaise(job: Pick<JobOut, 'expected_amount_rupees' | 'advance_paise'>): number {
  return Math.max((job.expected_amount_rupees ?? 0) * 100 - job.advance_paise, 0);
}

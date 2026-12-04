// The owner access line's props, named once for the line, the frame part that reads them and the design book's samples.
import type { AccessReply, OwnerSessionReply } from '../api/owner';

/** The login as the line sees it: its state and end time, never the csrf. */
export type OwnerLineSession = Pick<OwnerSessionReply, 'state' | 'ends_at'> & { readonly csrf?: never };

export interface OwnerLineProps {
  readonly access: AccessReply;
  /** Absent while the login is unread or its read failed, so the line names no unlock address. */
  readonly session?: OwnerLineSession;
  readonly onOwnerHost: boolean;
  readonly unlockAddress: string;
  readonly locking: boolean;
  readonly refusal?: string;
}

export type OwnerLineState = 'writes-off' | 'off-owner-host' | 'no-login' | 'unlocked';

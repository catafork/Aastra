export type { BusinessProfile } from '../lib/apiClient';

export type {
  CommandGuideItem,
  CommandResult,
  InventoryItem,
  LedgerCategory,
  LedgerEntry,
  PartyContact,
  PartyRole,
  PendingAction,
  AastraWorkspaceState as WorkspaceState,
} from '../utils/aastraEngine';

export type { BusinessType } from '../utils/validation';

export type PageId = 'home' | 'capabilities' | 'workflow' | 'security' | 'login' | 'workspace';

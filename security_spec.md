# AASTRA Security Specification

## 1. Data Invariants
1. **Strict Tenant Isolation**: Every business profile lives at `/businesses/{businessId}` where `businessId == request.auth.uid`. Only the owning authenticated user can read, create, update, or delete their profile.
2. **Master Gate on Subcollections**: Every document under `inventory`, `ledger`, `messages`, and `suppliers` belongs to its parent `/businesses/{businessId}` document and carries `ownerId == request.auth.uid`. Writes verify parent existence/ownership via `get()`.
3. **Immutable Ownership & Timestamps**: `ownerId` and `createdAt` can never change after creation; `createdAt` and `updatedAt` must equal `request.time`.
4. **Strict Keys & Types**: Every `create` enforces `hasAll` and `hasOnly` matching `firebase-blueprint.json`. Every `update` wraps `isValid[Entity]` and restricts changed fields via `affectedKeys().hasOnly(...)`.
5. **No Blanket Reads**: No `allow read: if isSignedIn()` anywhere. Every `list` query explicitly enforces `resource.data.ownerId == request.auth.uid`.
6. **PII Isolation**: `/walkthroughRequests/{requestId}` accepts strictly validated `create` requests and denies all `get`, `list`, `update`, and `delete` operations from client SDKs.
7. **ID Hardening**: Single-document `get`, `create`, `update`, and `delete` rules enforce `isValidId(id)` (`^[a-zA-Z0-9_\-]+$`, `<= 128` chars).

## 2. Adversarial "Dirty Dozen" Payloads (Expected: PERMISSION_DENIED)
1. **Cross-tenant read**: User B attempts `get /businesses/userA/inventory/item-1`.
2. **Cross-tenant list**: User B queries `/businesses/userA/ledger` without owning `userA`.
3. **Spoofed ownerId on create**: User A creates `/businesses/userA/inventory/item-2` with `ownerId: "userB"`.
4. **Shadow field injection**: User A creates `/businesses/userA` including extra key `isAdmin: true`.
5. **Immutable ownerId mutation**: User A updates `/businesses/userA/messages/msg-1` changing `ownerId` to `"userB"`.
6. **Forged client timestamp**: User A creates `/businesses/userA/ledger/tx-1` with a past client `createdAt` instead of `request.time`.
7. **Oversized string poisoning**: User A creates an inventory item with `name` of 500 characters (`> 120` max).
8. **Invalid document ID**: User A attempts `create /businesses/userA/inventory/bad$id!with*spaces`.
9. **Negative ledger amount**: User A creates `/businesses/userA/ledger/tx-neg` with `amount: -500`.
10. **Invalid message channel**: User A creates `/businesses/userA/messages/msg-bad` with `channel: "unknown"`.
11. **Public read of walkthrough PII**: Any signed-in or unauthenticated user attempts `list /walkthroughRequests`.
12. **Client modification of ledger history**: User A attempts `update` on `/businesses/userA/ledger/tx-1` (ledger entries are append/delete only, never silently rewritten).

## 3. Verification Matrix
- `isValidBusinessProfile`, `isValidInventoryItem`, `isValidLedgerEntry`, `isValidBusinessMessage`, `isValidSupplierQuote`, and `isValidWalkthroughRequest` enforce exact bounds synchronized with `firebase-blueprint.json` and `src/utils/validation.ts`.
- All rules are linted with `@firebase/eslint-plugin-security-rules` before finalizing `firestore.rules` and deploying via `fax.DeployRules`.

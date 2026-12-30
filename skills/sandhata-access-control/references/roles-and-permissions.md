# Roles and permissions

## Design

- **Permissions** name an action on a kind of thing: `invoices.refund`, `members.invite`. Code asks for permissions.
- **Roles** are named sets of permissions, in one table or file. Only that table knows role names.
- Start with three or four roles. Add a permission when two people who share a role need to differ, not in advance.
- **Give new permissions to nobody by default.** Say in the PR which roles get it, and check that a migration doesn't widen an existing role.
- Keep "which action" (role) apart from "which records" (tenant, team, owner). A role that needs "only their own" gets a rule on the query, not a second role.
- If rules depend on relations between things (folders shared with groups that contain groups), look at a policy engine or a relation-based system before writing it by hand. For roles inside a tenant, a table is enough.
- An unknown role or permission is an error. It never counts as "allowed", or as the lowest role.

## The user interface

The server sends the user's permissions, and the interface hides what they can't use. That's a courtesy. The server checks again. Don't copy the role table into the front end, where it drifts.

## Handing out access

The most common way to more power is a legitimate feature. For inviting, changing roles, assigning staff, creating keys and transferring ownership, check all of these:

1. The caller has the permission to do it.
2. **Both sides are in the caller's tenant:** the user *and* the thing they're assigned to.
3. The role being given holds no permission that the caller lacks. The list a caller may see follows the same rule, so a tenant admin never sees staff accounts.
4. Platform roles can't be given through a tenant's screens or API at all.
5. Someone else has to change your own role, and the last admin can't be removed.
6. Sign-up ignores a `role`, `tenant_id`, `is_admin` or `verified` field in the request.

**Invitations:** for one address and one role, single use, expire in days, stored as a hash. They're accepted by an account that has proved it owns that address, and stop working when the inviter loses the right to invite.

## Fields as well as records

- **Reading:** answer with an explicit response model. Returning the database row leaks the next column someone adds.
- **Writing:** accept an explicit list of fields and refuse unknown ones. `update(**body)` lets a caller set `role` or `tenant_id`. In Postgres, grant `update` on the columns that may change.

## API keys

- A key belongs to a tenant and has **its own, smaller set of permissions**. It isn't its creator with a longer lifetime.
- It has an expiry date, a name, and a "last used" time. Two can be valid at once, for rotation.
- Show it once and store a SHA-256 hash. A fast hash is right for a long random key, though never for a password. Give it a recognisable prefix so that secret scanners find it.
- It can't create keys, change roles, or weaken MFA or sign-in settings. Those need a person with a fresh session.
- Check it on every request, with the same four questions. If you cache the lookup, clear it on revocation and keep it for seconds.

## Status codes

| Case | Answer |
|---|---|
| No session, or one that's wrong, expired or suspended | 401, one text for all |
| Signed in, but the role doesn't allow the action at all | 403 |
| Record in another tenant, or that this user may not know about | 404, the same body and headers as an unknown ID |
| Tenant in the request isn't one of the caller's | 403 or 404: pick one for the whole API |

Check the permission before you load the record. Then a 403 says something about the role and nothing about the record. **Follow the repo if it has settled on other codes,** and be consistent.

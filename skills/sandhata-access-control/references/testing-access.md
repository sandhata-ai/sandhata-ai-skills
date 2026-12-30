# Testing access

Start from `assets/python/tests/test_access.py`. `sandhata-test-automation` covers where such tests run and how to keep them independent.

## Set up

- **A real database with the real migrations, and the service's own login.** A test that connects as a superuser or owner proves nothing about policies: they don't apply to it.
- Two tenants per test with the same kinds of data, and a user in each role. Create them with an admin connection, not through the code under test.
- Synthetic data only.

## What to test

1. **Each entry point is on a list** with the permission it needs, written by hand in the test. The test compares it with the routes that the app really serves, so a new route without a check fails.
2. **Signed out**, and with an invented session: 401.
3. **Every role on every route:** what it may do works, and the rest gives 403. Generate it from the list.
4. **Another tenant's record** in the path: 404.
5. **Another tenant's ID in the body**, a filter or a nested object: the same answer as for an ID that doesn't exist, and nothing of theirs in it. Test it with *our* record in the path. With theirs in both, the 404 comes from the path and the body is never looked at.
6. **Lists, searches, counts and exports** contain only our rows, also when the request asks for the other tenant.
7. **After every refusal, nothing changed,** in either tenant. A 404 after the update has run is still a leak.
8. **Losing access:** suspended tenant, inactive user, removed member, lower role, expired session, revoked key.
9. **The database on its own:** the service's login sees nothing without a tenant, and nothing after the transaction ends.

Use the *most powerful* role of tenant A against tenant B. A test with a viewer may pass because of the role, and hide that the tenant isn't checked.

**See them fail.** Remove the permission from the route, switch the policy off, connect as the owner. Each has to turn at least one test red.

## Attacks to try

On a local or throwaway system, with two synthetic tenants:

- Swap every ID in turn: path, query, body, header, cookie, nested object, array with one of ours and one of theirs
- Add fields nobody asked for: `role`, `tenant_id`, `is_admin`, `owner_id`
- Leave the tenant out, send it empty, send it twice, send it in another case
- Call admin routes as an ordinary user, and older versions of the API
- Use another method: `PUT` where the screen uses `PATCH`, `HEAD`, a batch or GraphQL alias
- Assign our user to their record, and their user to ours
- Take something unique that they hold: an email address, number, domain or slug
- Compare the answers for "theirs" and "doesn't exist": status, body, headers, time
- Reuse an old token after sign-out, a password change, a demotion or a suspension
- Use a key where a session is expected, a reset token as a session, and a socket token twice
- Open a signed file link as someone else, and after access has ended
- Two tenants at the same moment, over a pool with one connection
- Ask the AI assistant for another customer's data, directly and through a document it reads

## Reading code for gaps

Search for: queries by `id` alone, tenant IDs read from the request, role names in conditions, `if tenant` around a filter, raw SQL, database connections outside the scoped helper, caches without the tenant in the key, routers registered without the shared dependency, and `TODO` near auth. For a removed check, find out why with `git log -S`.

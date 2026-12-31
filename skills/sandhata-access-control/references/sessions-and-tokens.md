# Sessions and tokens

**Use the identity provider or the framework** for passwords, MFA, single sign-on and recovery. Don't write your own. This page is about using them well.

## Session or JWT?

| | Session in the database | Short-lived JWT |
|---|---|---|
| Ending it | Delete the row | Wait for it to expire, or keep a list, which is a session again |
| Role change | Counts on the next request | The token keeps the old role |
| Use for | **The default for our own web apps** | Calls between services, tokens from an identity provider |

If the repo uses JWTs for people, keep them to 5–15 minutes, and look up the user, membership and tenant on each request, or at least a version number that changes when access does. **Take only the identity from the token. Read the role from the database.**

## Session cookies

- A random value of 32 bytes. Store its SHA-256 hash. It carries no meaning.
- `__Host-session`, with `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/` and no `Domain`. Never in `localStorage`, a URL or a log.
- New value at sign-in, at MFA and when the tenant or role changes. Never accept one that the server didn't issue.
- Two limits, both checked on the server: since last use (15–30 minutes for sensitive systems) and since sign-in (hours, not weeks). Agree them with the client.
- Signing out deletes the row. So do a password change, an MFA reset and "sign out everywhere".
- **Cross-site requests:** `SameSite=Lax` doesn't cover everything, such as a sibling subdomain. Also refuse a request that changes something when its `Origin` isn't ours, and never change anything on a `GET`.
- An empty cookie, or one that merely exists, isn't a session. A proxy or middleware that only looks for the cookie is a redirect helper, not a check.

## Checking a JWT

Use a maintained library and give it everything explicitly:

```python
claims = jwt.decode(
    token,
    signing_key,
    algorithms=["RS256"],  # ours, never the one in the token
    audience=AUDIENCE,
    issuer=ISSUER,
    options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    leeway=30,
)
```

- **`require` matters.** Without it, many libraries accept a token that has no `exp`, and it never expires.
- One algorithm per key. Never `none`, and never both HMAC and public-key algorithms on one endpoint.
- `kid`, `jku` and `x5u` come from the caller. Look `kid` up in keys you already trust, and don't fetch a URL that the token names.
- Different kinds of token (sign-in, reset, socket, call-back) differ in audience or `typ`, so that one can't be used as another.
- A shared secret has at least 32 random bytes, with no fallback value in the code.

Test it with a token that's expired, has no `exp`, is signed with another key, uses `alg: none`, and is meant for another audience.

## OAuth and single sign-on

- Authorisation code with PKCE (`S256`). Not the implicit or password grant.
- Redirect addresses match exactly. No wildcards, and no open redirect after sign-in: accept only a path on our own site.
- Check `state` (or PKCE) and `nonce`. Refresh tokens rotate, and reuse of an old one ends the session.
- **Link accounts by the provider's issuer and `sub`, not by email address.** An address that the provider hasn't verified can belong to anyone.
- A tenant's own single sign-on may sign in only to that tenant.

## Sockets, media streams and webhooks

- **WebSocket:** check before accepting. For our own pages, the session cookie plus an `Origin` check. Elsewhere, a token from an authenticated request: single use, about a minute, for one channel and one resource. Avoid tokens in the URL, which ends up in logs. If a browser or provider leaves no choice, use only such a single-use token.
- Check again while it's open: close it when the session ends, the key is revoked or the tenant is suspended.
- **Webhooks in:** verify the provider's signature over the raw body, in constant time, before parsing. Refuse old timestamps, and remember event IDs so that a replay does nothing. Find the tenant from *our* record of the external ID, not from the payload. `sandhata-api-design` has a template for receiving and sending them.
- **Between services:** a workload identity or a signed token with an audience. "Only reachable on the internal network" isn't a check. If one service acts for a user, pass the user on and check again.

## Sign-in, reset and MFA

- **Same answer, same timing** for "no such account", "wrong password" and "suspended". The same goes for reset, sign-up and invitation. The details go in the log, without the address.
- Rate limits per account and per address, in a shared store and not in memory. Take the client address from the number of proxies you really have.
- Compare addresses in one normal form (trimmed, lower case) at sign-up, sign-in and invitation.
- Reset links: random, single use, under an hour, stored as a hash. Using one ends all sessions. The link is built from configuration, never from the `Host` header.
- Changing a password, an email address, MFA or a security setting asks for the password or second factor again.
- Turning MFA off, or resetting it for someone, is a permission of its own. It's recorded and announced to the user.

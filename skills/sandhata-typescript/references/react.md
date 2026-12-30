# React and Next.js

Check the installed versions first. Caching defaults, async request APIs and file names have changed between Next.js majors, so read the docs for **that** version when unsure.

## Server and client
- Components are server components until a file says `"use client"`. Put that line as low in the tree as you can, on the part that needs state or events.
- **Every prop that crosses to a client component is sent to the browser,** used or not. Pass the three fields it shows, not the whole record.
- Start modules that hold secrets or database access with `import "server-only"`, so importing one from the client fails the build.
- `"use server"` doesn't mean "runs on the server". It **publishes each exported function as an endpoint** that anyone can call with any arguments.

## Server actions and route handlers
In this order, in every one:
1. **Who is calling?** Read the session on the server. A layout or proxy check alone isn't enough, because the action can be called directly.
2. **What did they send?** Parse it with a schema.
3. **May they do this to this record?** Load it scoped to their tenant.
4. Do the work, log failures, and return a generic error shape.

Also:
- State-changing requests aren't `GET`: links are prefetched. Check the origin on route handlers that use cookies.
- A route that forwards to a backend takes the target from a **fixed list**, never from the request. Otherwise it's an open door to your internal network (SSRF). Reject `..` in path parts, and forward only the headers and status you mean to.
- `await` the forwarded call inside `try`. Without it, a rejection skips your error handling.
- Keep session tokens in cookies with `HttpOnly`, `Secure` and `SameSite`, not in `localStorage`, where any injected script can read them.

## Data
- Fetch on the server, or through the repo's data library. Avoid `useEffect` plus `fetch`: it brings races, waterfalls and no cache.
- Start independent requests together. Stream slow parts with `Suspense` rather than holding up the page.
- Show the loading, empty and error states. All three, every time.
- Never cache one tenant's data where another can get it. Check what a cache is keyed on before you add it.

## State and effects
- **Don't copy props or other state into state.** Calculate it while rendering. To reset a component for a new record, give it a `key`.
- Keep one owner per piece of state. Put filters, tabs and pages in the URL, so that links and the back button work.
- If you do need an effect, list every dependency and clean up. For a request, that means cancelling it:

```tsx
useEffect(() => {
  const stop = new AbortController();
  load(query, stop.signal).then(
    (rows) => {
      if (!stop.signal.aborted) setRows(rows);
    },
    (error: unknown) => {
      if (!stop.signal.aborted) onError(error);
    },
  );
  return () => {
    stop.abort();
  };
}, [load, onError, query]);
```

- Never silence `react-hooks/exhaustive-deps`. If a dependency changes too often, fix that.
- `useMemo`, `useCallback` and `memo` are for a problem you've measured. With the React compiler on, leave them out.
- Undo an optimistic update when the save fails, and tell the user.

## Rendering
- List keys come from the data, not from the index or a random value.
- `count && <List />` shows a `0`. Write `count > 0 && …`.
- A hydration warning means the server and browser rendered different things, often a date, a locale or a random value. Fix the cause.
- Don't use `dangerouslySetInnerHTML` without a sanitiser such as DOMPurify. For a link from user data, allow only `https:`, `http:` and `mailto:`. React 19 blocks `javascript:` URLs, but older versions don't, and other schemes still get through.

## Accessibility
- Every input has a `label`, every icon button has a name, and every image has `alt` (empty if it's decoration).
- Use the design system's dialog, menu and combobox. Focus handling is hard to get right by hand.
- Colour is never the only signal. Tab through the change before you call it done.

# Concurrency

Write it sequentially first. Add goroutines when there's waiting to overlap or measured CPU work to split.

## Before you write `go`
1. **Who owns it?** The function that starts it waits for it.
2. **How does it stop?** It watches `ctx.Done()`, or its input channel closes.
3. **Where does its error go?** A panic in a goroutine crashes the whole process, whatever its caller recovers.

## Choose the tool

| Need | Use |
|---|---|
| Run N tasks, stop on the first error | `errgroup.WithContext` with `SetLimit` |
| Run N tasks that can't fail | `sync.WaitGroup` (`wg.Go` from Go 1.25) |
| Protect fields of a struct | `sync.Mutex`, declared just above the fields it guards |
| A counter or flag | Typed atomics such as `atomic.Int64` |
| Hand work or results over | A channel, unbuffered unless you can justify the size |
| Do something once | `sync.OnceValue` |

```go
g, ctx := errgroup.WithContext(ctx)
g.SetLimit(8)
for _, id := range ids {
	g.Go(func() error { return s.sync(ctx, id) })
}
if err := g.Wait(); err != nil {
	return fmt.Errorf("sync tenants: %w", err)
}
```

`errgroup` is in `golang.org/x/sync`. Before Go 1.22 (the `go` line, not the toolchain), all iterations share one loop variable, so copy it inside the loop.

## Rules
- **Only the sender closes a channel.** Sending on a closed channel panics.
- Every blocking send, receive or `select` in a goroutine also watches `ctx.Done()`. Otherwise it leaks when the caller goes away.
- Never hold a lock across I/O, a channel operation or a callback.
- Don't copy a struct that contains a lock. Use pointer receivers.
- Maps aren't safe for concurrent writes. The runtime ends the process, and `recover` can't catch it.
- Call `cancel` on every derived context, normally with `defer`.
- Context values carry request metadata, such as a call ID, under an unexported key type. They don't carry dependencies or optional parameters.
- Work that must outlive the request uses `context.WithoutCancel(ctx)` with its own timeout, and something else owns and waits for it.

## Graceful shutdown

```go
ctx, stop := signal.NotifyContext(ctx, syscall.SIGINT, syscall.SIGTERM)
defer stop()

serveErr := make(chan error, 1)
go func() { serveErr <- srv.Serve(ln) }()

select {
case err := <-serveErr:
	return fmt.Errorf("serve: %w", err)
case <-ctx.Done():
}
// ctx is already cancelled here, so the deadline needs a context of its own.
shutdownCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Second)
defer cancel()
if err := srv.Shutdown(shutdownCtx); err != nil {
	return fmt.Errorf("shutdown: %w", err)
}
return nil
```

Keep the deadline shorter than the platform's grace period (30 seconds by default in Kubernetes).

## Prove it
- `go test -race` finds only the races that actually happen in the run, so a test has to exercise the concurrent path.
- Test timeouts and tickers with `testing/synctest` (Go 1.25), which uses a fake clock, instead of `time.Sleep`.
- In packages that start goroutines, check for leaks: wait for them in the test, or use `go.uber.org/goleak`.

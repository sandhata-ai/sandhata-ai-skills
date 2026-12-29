# Errors, logging, configuration and HTTP

## Errors

Use a **sentinel** (`var ErrNotFound = errors.New("not found")`) for a condition callers check, and a **type** when they need data:

```go
// UpstreamError reports that an upstream refused or couldn't complete a request.
type UpstreamError struct {
	Kind   string // "unreachable", "status" or "malformed"
	Status int    // the HTTP status when Kind is "status"
}

func (e *UpstreamError) Error() string {
	return fmt.Sprintf("upstream %s (status %d)", e.Kind, e.Status)
}
```

Rules:
- Error text is lower case with no full stop, because it gets wrapped: `load tenant: read row: not found`.
- **Return it or log it, not both.** Log at the top, where the request ends.
- `%w` makes the cause part of your API. At a package or service boundary, translate it to your own error or use `%v`.
- **Drop the cause when it could hold a credentialed URL, a token or upstream text.** `net/http` errors are `*url.Error`, which contain the URL including its query. Go masks the password, but not a token in the query.
- **Return a literal `nil`,** not a nil pointer held in a typed variable: an `error` that holds a nil `*UpstreamError` isn't equal to `nil`.
- Check the error from `Close` on anything you **wrote** to, since that's where a failed write can surface.
- `recover` belongs only at the edge of a request or worker, where it logs the panic and returns a generic failure.

## Logging

```go
logger := slog.New(slog.NewJSONHandler(os.Stderr, nil))
logger.InfoContext(ctx, "call started", slog.String("call_id", callID))
```

- Create the logger in the entry point and pass it in. Libraries accept a `*slog.Logger` and never call `slog.SetDefault`.
- Keep the message constant and put the values in attributes, so logs can be grouped.
- **Include the request or call ID** on every line of a request path. `logger.With` does it once.
- **Hold secrets in a type that can't print itself,** like `Secret` below. A `LogValue` method isn't enough: slog calls it on the attribute itself, not on a field inside a struct, so logging the struct as JSON prints the secret.
- Even so, never log a whole configuration or request struct.

## Configuration and secrets

```go
// Secret holds a value that logs, fmt and JSON show as REDACTED.
type Secret struct {
	value *string // a pointer, because fmt can't call the methods of unexported fields
}

// NewSecret wraps value.
func NewSecret(value string) Secret { return Secret{value: &value} }

// Reveal returns the value. Call it only where the value is used.
func (s Secret) Reveal() string {
	if s.value == nil {
		return ""
	}
	return *s.value
}

// String hides the value from fmt.
func (Secret) String() string { return "REDACTED" }

// GoString hides the value from %#v.
func (Secret) GoString() string { return "REDACTED" }

// MarshalText hides the value from JSON and slog.
func (Secret) MarshalText() ([]byte, error) { return []byte("REDACTED"), nil }

// Config is the service configuration, read once at startup.
type Config struct {
	Addr        string
	DatabaseURL Secret
}

// Load reads the configuration through getenv and reports every missing variable at once.
func Load(getenv func(string) string) (Config, error) {
	cfg := Config{
		Addr:        cmp.Or(getenv("ADDR"), "127.0.0.1:8080"),
		DatabaseURL: NewSecret(getenv("DATABASE_URL")),
	}
	var errs []error
	if cfg.DatabaseURL.Reveal() == "" {
		errs = append(errs, errors.New("DATABASE_URL is required"))
	}
	return cfg, errors.Join(errs...)
}
```

- `os.Getenv` appears only in `main`, which passes it in. Tests pass a map lookup, so they don't change the process environment.
- Every variable has an entry in `.env.example` and in each environment's deploy config. Mention new ones in the PR.
- **Secrets never come from flags:** they show up in `ps` and shell history.

## HTTP clients

```go
client := &http.Client{
	Timeout: 10 * time.Second,
	// Never hand credentials to another host.
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}
```

- Create one client and reuse it. A client per request leaks connections.
- Build requests with `http.NewRequestWithContext`. Always close the body, and check the status code: a 500 isn't an error in Go.
- **Cap what you read.** `io.LimitReader` cuts the data off silently, so read one byte more than the limit and treat that as an error:

```go
body, err := io.ReadAll(io.LimitReader(res.Body, maxBody+1))
if err != nil {
	return nil, &UpstreamError{Kind: "unreachable"}
}
if len(body) > maxBody {
	return nil, &UpstreamError{Kind: "malformed"}
}
```

- Before a URL goes into a log or error, strip the user, password, query and fragment:

```go
func shown(u *url.URL) string {
	return (&url.URL{Scheme: u.Scheme, Host: u.Host, Path: u.Path}).String()
}
```

- Retry with a limit and backoff, only for idempotent operations, and stop when `ctx` is done.

## HTTP servers

- Set `ReadHeaderTimeout`, `ReadTimeout`, `WriteTimeout` and `IdleTimeout`. The defaults are unlimited. For streaming, adjust one response with `http.ResponseController` rather than removing the limit.
- Limit request bodies with `http.MaxBytesReader`.
- On `SIGTERM`, call `Shutdown` with a deadline (see `concurrency.md`).
- Don't import `net/http/pprof` in a public server: it adds debug endpoints to the default mux.

## Databases

- Use the `…Context` methods with placeholders. Never build SQL with `fmt.Sprintf`.
- Close `rows` and check `rows.Err()` after the loop. Without it, a broken connection looks like a short result.
- `defer tx.Rollback()` straight after `BeginTx`. It does nothing once the commit succeeds.
- Set `SetMaxOpenConns`: the default is unlimited.

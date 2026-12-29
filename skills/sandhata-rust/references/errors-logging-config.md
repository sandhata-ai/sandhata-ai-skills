# Errors, logging, configuration and HTTP

## Errors

One enum per area that callers care about, with fields they can match on:

```rust
/// Why a call to the upstream failed.
#[derive(Debug, thiserror::Error)]
#[non_exhaustive]
pub enum UpstreamError {
    /// The upstream couldn't be reached in time.
    #[error("upstream unreachable")]
    Unreachable,
    /// The upstream answered with an error status.
    #[error("upstream returned status {0}")]
    Status(u16),
    /// The answer was too large or not in the expected format.
    #[error("upstream sent a malformed response")]
    Malformed,
}
```

Rules:
- Error text is lower case with no full stop.
- `#[source]` or `#[from]` keeps the cause. Don't also print the cause in the message, or it appears twice in the chain.
- `#[from]` makes the other crate's error part of your public API. At a boundary, map it to your own variant.
- **Drop the cause when it could hold a credentialed URL, a token or upstream text.** `reqwest::Error` includes the full URL: call `.without_url()` before logging or keeping it.
- `anyhow` is for the application layer. Add what you were doing with `.context("load tenant")`. Never put it in a library's public API.
- Log an error once, where it's handled, not at every level it passes through.
- `#[must_use]` goes on types and functions whose result is a mistake to ignore.
- A panic in a request handler must not take the service down. Know what your framework does with it, and don't set `panic = "abort"` if you depend on catching it.

## Logging

```rust
#[tracing::instrument(skip_all, fields(call_id = %call.id))]
async fn handle(call: Call) -> Result<Reply, AppError> {
    tracing::info!("call started");
    // …
}
```

- **Always write `skip_all`** and name the fields you want. By default `#[instrument]` records **every argument** with its `Debug` output, secrets and personal data included.
- Keep the message constant and put the values in fields.
- Only the binary installs a subscriber, normally JSON in production. Libraries just emit events.
- Don't hold a `span.enter()` guard across `.await`. Use `#[instrument]` or `.instrument(span)`.
- Don't derive `Debug` or `Serialize` on a type that holds a secret or personal data unless those fields are redacted.

## Configuration and secrets

```rust
/// The service configuration, read once at startup.
#[derive(Debug)]
pub struct Config {
    /// Where to listen.
    pub addr: String,
    /// The database to use.
    pub database_url: SecretString,
}

impl Config {
    /// Reads the configuration through `get`.
    ///
    /// # Errors
    /// Returns the names of all required variables that are missing or empty.
    pub fn load(get: impl Fn(&str) -> Option<String>) -> Result<Self, ConfigError> {
        let get = |name: &str| get(name).filter(|value| !value.is_empty());
        let Some(database_url) = get("DATABASE_URL") else {
            return Err(ConfigError::Missing(vec!["DATABASE_URL"]));
        };
        Ok(Self {
            addr: get("ADDR").unwrap_or_else(|| "127.0.0.1:8080".to_owned()),
            database_url: database_url.into(),
        })
    }
}
```

- `std::env::var` appears only in `main`, which passes it in. Tests pass a closure. Setting variables from a test is `unsafe` in the 2024 edition, because other threads may be reading them.
- Every variable has an entry in `.env.example` and in each environment's deploy config. Mention new ones in the PR.
- `SecretString` hides its value from `Debug` and clears it from memory when dropped. Call `expose_secret()` only where the value is used.
- **Secrets never come from flags:** they show up in `ps` and shell history.

## HTTP clients

```rust
let client = reqwest::Client::builder()
    .connect_timeout(Duration::from_secs(3))
    .timeout(Duration::from_secs(10))
    // Never hand credentials to another host.
    .redirect(reqwest::redirect::Policy::none())
    .build()?;
```

- Build one client and clone it. Clones share the connection pool.
- Check the status: `send()` returns `Ok` for a 500. `error_for_status()` puts the URL in its error, so add `.without_url()`.
- **Cap what you read.** `.bytes()`, `.text()` and `.json()` read everything. Read with `.chunk()` in a loop and stop at your limit.
- Before a URL goes into a log or error, strip the user, password, query and fragment.
- Retry with a limit and backoff, only for idempotent operations.

## HTTP servers
Set a request timeout, a body size limit and a concurrency limit. In axum these are `tower` layers, and only the body limit (2 MB) is there by default.

## Databases
Use bound parameters (`sqlx::query!`, `.bind(…)`), never `format!` into SQL. Give the pool a maximum size and an acquire timeout. A transaction rolls back when dropped, so call `commit` explicitly.

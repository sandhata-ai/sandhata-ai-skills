//! Errors are the documented ones, and don't repeat what was sent.
use std::{
    io,
    process::Command,
    sync::{Arc, LazyLock, Mutex},
};

use axum::{Router, body::Body, http::Request, routing::get};
use http_body_util::BodyExt;
use serde_json::Value;
use tower::ServiceExt;

const GOOD: &str = r#"{"amount":1,"currency":"EUR"}"#;
const JSON: &str = "application/json";

struct Sent<'a> {
    method: &'a str,
    path: &'a str,
    body: &'a str,
    key: &'a str,
    kind: &'a str,
}

const LIST: Sent = Sent {
    method: "GET",
    path: "/v1/invoices",
    body: "",
    key: "",
    kind: JSON,
};
const CREATE: Sent = Sent {
    method: "POST",
    path: "/v1/invoices",
    body: GOOD,
    key: "k",
    kind: JSON,
};

async fn send(router: Router, sent: Sent<'_>) -> (u16, String, String) {
    LazyLock::force(&LOG);
    let request = Request::builder()
        .method(sent.method)
        .uri(sent.path)
        .header("content-type", sent.kind)
        .header("idempotency-key", sent.key)
        .body(Body::from(sent.body.to_owned()))
        .unwrap();
    let answer = router.oneshot(request).await.unwrap();
    let status = answer.status().as_u16();
    let kind = answer.headers()["content-type"]
        .to_str()
        .unwrap()
        .to_owned();
    let body = answer.into_body().collect().await.unwrap().to_bytes();
    (status, kind, String::from_utf8(body.to_vec()).unwrap())
}

fn check_problem((status, kind, text): &(u16, String, String), expected: u16) {
    assert_eq!(*status, expected, "{text}");
    assert_eq!(kind, "application/problem+json");
    let problem: Value = serde_json::from_str(text).unwrap();
    assert_eq!(problem["status"], expected);
    assert!(problem["request_id"].is_string());
    assert!(!text.contains("hunter2"));
}

#[tokio::test]
async fn errors_are_the_documented_ones() {
    let large = "9".repeat(3_000_000);
    for (sent, expected) in [
        (
            Sent {
                path: "/nothing",
                ..LIST
            },
            404,
        ),
        (
            Sent {
                method: "DELETE",
                ..LIST
            },
            405,
        ),
        (
            Sent {
                path: "/v1/invoices?limit=hunter2",
                ..LIST
            },
            400,
        ),
        (
            Sent {
                path: "/v1/invoices?limit=101",
                ..LIST
            },
            422,
        ),
        (Sent { key: "", ..CREATE }, 422),
        (
            Sent {
                body: r#"{"amount":0,"currency":"EUR"}"#,
                ..CREATE
            },
            422,
        ),
        (
            Sent {
                body: r#"{"amount":"hunter2","currency":"EUR"}"#,
                ..CREATE
            },
            422,
        ),
        (
            Sent {
                body: "{hunter2",
                ..CREATE
            },
            400,
        ),
        (
            Sent {
                kind: "text/csv",
                ..CREATE
            },
            415,
        ),
        (
            Sent {
                body: &large,
                ..CREATE
            },
            413,
        ),
    ] {
        check_problem(&send(billing::api().0, sent).await, expected);
    }
}

/// What this process logs. One for all tests: with one for each, a test that runs at the same moment
/// without any can make `tracing` skip the line.
static LOG: LazyLock<Log> = LazyLock::new(|| {
    let log = Log::default();
    let copy = log.clone();
    let writer = move || copy.clone();
    let subscriber = tracing_subscriber::fmt().with_writer(writer).finish();
    tracing::subscriber::set_global_default(subscriber).unwrap();
    log
});

#[derive(Clone, Default)]
struct Log(Arc<Mutex<Vec<u8>>>);

impl io::Write for Log {
    fn write(&mut self, line: &[u8]) -> io::Result<usize> {
        self.0.lock().unwrap().write(line)
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

impl Log {
    /// The lines of one request.
    fn of(&self, request_id: &str) -> String {
        let text = String::from_utf8(self.0.lock().unwrap().clone()).unwrap();
        let lines = text.lines().filter(|line| line.contains(request_id));
        lines.collect::<Vec<_>>().join("\n")
    }
}

fn request_id(text: &str) -> String {
    let problem: Value = serde_json::from_str(text).unwrap();
    problem["request_id"].as_str().unwrap().to_owned()
}

#[tokio::test]
async fn a_panic_is_answered_and_logged_with_the_request_id() {
    async fn fixed() -> &'static str {
        panic!("hunter2")
    }
    async fn formatted() -> &'static str {
        panic!("hunter{}", 1 + 1)
    }
    for handler in [get(fixed), get(formatted)] {
        let router = billing::with_errors(Router::new().route("/v1/invoices", handler));
        let answer = send(router, LIST).await;
        check_problem(&answer, 500);
        let line = LOG.of(&request_id(&answer.2));
        assert!(line.contains("hunter2"), "{line}");
    }
}

#[tokio::test]
async fn a_refusal_is_logged_without_what_was_sent() {
    let answer = send(
        billing::api().0,
        Sent {
            body: "{hunter2",
            ..CREATE
        },
    )
    .await;
    let line = LOG.of(&request_id(&answer.2));
    assert!(
        line.contains("refused") && !line.contains("hunter2"),
        "{line}"
    );
}

#[tokio::test]
async fn valid_requests_work() {
    let (status, _, text) = send(billing::api().0, CREATE).await;
    assert_eq!(status, 201, "{text}");
    let (status, _, text) = send(billing::api().0, LIST).await;
    assert_eq!(
        (status, text.as_str()),
        (200, r#"{"items":[],"next_cursor":null}"#)
    );
}

#[test]
fn the_command_prints_the_contract_with_every_operation() {
    let done = Command::new(env!("CARGO_BIN_EXE_openapi"))
        .output()
        .unwrap();
    assert!(done.status.success());
    let contract: Value = serde_json::from_slice(&done.stdout).unwrap();
    let invoices = &contract["paths"]["/v1/invoices"];
    assert!(invoices["get"].is_object() && invoices["post"].is_object());
}

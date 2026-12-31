//! The operations. The contract is made from these types and attributes.
use std::any::Any;

use axum::{
    Json, Router,
    extract::{
        FromRequest, FromRequestParts, Query,
        rejection::{JsonRejection, QueryRejection},
    },
    http::{HeaderMap, HeaderValue, StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::{Deserialize, Serialize};
use tower_http::catch_panic::CatchPanicLayer;
use utoipa::{
    IntoParams, Modify, OpenApi, ToSchema,
    openapi::security::{HttpAuthScheme, HttpBuilder, SecurityScheme},
};
use utoipa_axum::{router::OpenApiRouter, routes};
use uuid::Uuid;

/// What clients see of an invoice
#[derive(Serialize, ToSchema)]
pub struct Invoice {
    id: Uuid,
    /// In the currency's smallest unit
    amount: i64,
    currency: String,
    #[schema(required)]
    note: Option<String>,
}

/// One page of the list
#[derive(Serialize, ToSchema)]
pub struct InvoicePage {
    items: Vec<Invoice>,
    #[schema(required)]
    next_cursor: Option<String>,
}

/// What a client sends to create one
#[derive(Deserialize, ToSchema)]
pub struct NewInvoice {
    #[schema(minimum = 1)]
    amount: i64,
    #[schema(min_length = 3, max_length = 3)]
    currency: String,
}

/// The only error shape
#[derive(Serialize, ToSchema)]
pub struct Problem {
    #[serde(rename = "type")]
    kind: String,
    title: String,
    status: u16,
    request_id: String,
    /// Only for the log
    #[serde(skip)]
    cause: Option<String>,
}

/// Which part of the list
#[derive(Deserialize, IntoParams)]
#[into_params(parameter_in = Query)]
pub struct Page {
    #[param(minimum = 1, maximum = 100, default = 50)]
    limit: Option<u32>,
    cursor: Option<String>,
}

impl Page {
    /// The attributes above only describe the limits. Nothing checks them unless we do.
    fn checked_limit(&self) -> Result<u32, Problem> {
        let limit = self.limit.unwrap_or(50);
        if (1..=100).contains(&limit) {
            Ok(limit)
        } else {
            Err(Problem::new(StatusCode::UNPROCESSABLE_ENTITY))
        }
    }
}

#[utoipa::path(get, path = "/v1/invoices", operation_id = "invoices.list", params(Page),
    responses((status = 200, body = InvoicePage),
              (status = "4XX", body = Problem, content_type = "application/problem+json"),
              (status = "5XX", body = Problem, content_type = "application/problem+json")))]
async fn list(Search(page): Search<Page>) -> Result<Json<InvoicePage>, Problem> {
    let _ = (page.checked_limit()?, page.cursor);
    Ok(Json(InvoicePage {
        items: vec![],
        next_cursor: None,
    }))
}

#[utoipa::path(post, path = "/v1/invoices", operation_id = "invoices.create", request_body = NewInvoice,
    params(("Idempotency-Key" = String, Header, min_length = 1, max_length = 255)),
    responses((status = 201, body = Invoice),
              (status = "4XX", body = Problem, content_type = "application/problem+json"),
              (status = "5XX", body = Problem, content_type = "application/problem+json")))]
async fn create(
    headers: HeaderMap,
    Input(new): Input<NewInvoice>,
) -> Result<(StatusCode, Json<Invoice>), Problem> {
    let key = headers.get("idempotency-key").map_or(0, HeaderValue::len);
    if !(1..=255).contains(&key) || new.amount < 1 || new.currency.chars().count() != 3 {
        return Err(Problem::new(StatusCode::UNPROCESSABLE_ENTITY));
    }
    let invoice = Invoice {
        id: Uuid::new_v4(),
        amount: new.amount,
        currency: new.currency,
        note: None,
    };
    Ok((StatusCode::CREATED, Json(invoice)))
}

/// Takes the place of `Json` for input. axum's own refusal is plain text and repeats what was sent.
#[derive(FromRequest)]
#[from_request(via(Json), rejection(Problem))]
pub struct Input<T>(T);

/// The same for the query.
#[derive(FromRequestParts)]
#[from_request(via(Query), rejection(Problem))]
pub struct Search<T>(T);

impl Problem {
    fn new(status: StatusCode) -> Self {
        Self {
            kind: "about:blank".into(),
            title: status.canonical_reason().unwrap_or("Error").into(),
            status: status.as_u16(),
            request_id: Uuid::new_v4().to_string(),
            cause: None,
        }
    }
}

impl From<JsonRejection> for Problem {
    fn from(refused: JsonRejection) -> Self {
        Self::new(refused.status())
    }
}

impl From<QueryRejection> for Problem {
    fn from(refused: QueryRejection) -> Self {
        Self::new(refused.status())
    }
}

impl IntoResponse for Problem {
    fn into_response(self) -> Response {
        let status = StatusCode::from_u16(self.status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
        // With the request ID that the client gets, and without the value that was refused.
        if status.is_server_error() {
            tracing::error!(%status, request_id = self.request_id, cause = self.cause, "request failed");
        } else {
            tracing::info!(%status, request_id = self.request_id, "request refused");
        }
        let kind = [(header::CONTENT_TYPE, "application/problem+json")];
        (status, kind, Json(self)).into_response()
    }
}

// ADAPT: this only says that a sign-in is needed. Add the check itself.
struct Bearer;
impl Modify for Bearer {
    fn modify(&self, api: &mut utoipa::openapi::OpenApi) {
        let scheme = HttpBuilder::new().scheme(HttpAuthScheme::Bearer).build();
        api.components
            .get_or_insert_default()
            .add_security_scheme("bearer", SecurityScheme::Http(scheme));
    }
}

#[derive(OpenApi)]
#[openapi(info(title = "Billing", version = "1"), modifiers(&Bearer), security(("bearer" = [])))]
struct Description;

/// The service's routes, and the description made from the same list.
pub fn api() -> (Router, utoipa::openapi::OpenApi) {
    let (router, description) = OpenApiRouter::with_openapi(Description::openapi())
        .routes(routes!(list, create))
        .split_for_parts();
    (with_errors(router), description)
}

/// What the routes don't answer themselves: another path, another method, or a panic.
pub fn with_errors(router: Router) -> Router {
    router
        .fallback(async || Problem::new(StatusCode::NOT_FOUND))
        .method_not_allowed_fallback(async || Problem::new(StatusCode::METHOD_NOT_ALLOWED))
        .layer(CatchPanicLayer::custom(|panic: Box<dyn Any + Send>| {
            let text = panic.downcast_ref::<&str>().map(ToString::to_string);
            let cause = text.or_else(|| panic.downcast_ref::<String>().cloned());
            let status = StatusCode::INTERNAL_SERVER_ERROR;
            Problem {
                cause,
                ..Problem::new(status)
            }
            .into_response()
        }))
}

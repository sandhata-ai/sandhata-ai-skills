// Package api registers the operations. The contract is made from these types.
package api

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"runtime/debug"
	"sync"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humago"
)

// Problem is the only error shape. Huma's own repeats the values that were sent, passwords included.
type Problem struct {
	Type      string  `json:"type"`
	Title     string  `json:"title"`
	Status    int     `json:"status"`
	RequestID string  `json:"request_id"`
	Errors    []Field `json:"errors,omitempty" nullable:"false"`
}

// Field says which part of the request is wrong.
type Field struct {
	Field  string `json:"field"`
	Detail string `json:"detail"`
}

func (p *Problem) Error() string { return p.Title }

// GetStatus tells huma which status to send.
func (p *Problem) GetStatus() int { return p.Status }

// ContentType tells huma what the body is.
func (p *Problem) ContentType(string) string { return "application/problem+json" }

// newProblem also logs, with the request ID that the client gets. A refused value is in neither.
func newProblem(status int, message string, errs ...error) huma.StatusError {
	p := &Problem{Type: "about:blank", Title: http.StatusText(status), Status: status, RequestID: rand.Text()}
	var causes []error
	for _, err := range errs {
		if detail, ok := errors.AsType[*huma.ErrorDetail](err); ok {
			p.Errors = append(p.Errors, Field{Field: detail.Location, Detail: detail.Message})
		} else {
			causes = append(causes, err)
		}
	}
	switch {
	case status >= http.StatusInternalServerError:
		slog.Error("request failed", "reason", message, "status", status, "request_id", p.RequestID, "error", errors.Join(causes...))
	case status >= http.StatusBadRequest: // huma also asks for an empty one, to describe it
		slog.Info("request refused", "reason", message, "status", status, "request_id", p.RequestID)
	}
	return p
}

// huma has one error shape for the whole process, so it's set once and not for each API.
var useProblem = sync.OnceFunc(func() { huma.NewError = newProblem })

func writeProblem(w http.ResponseWriter, status int, message string, errs ...error) {
	w.Header().Set("Content-Type", "application/problem+json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(newProblem(status, message, errs...)) // the client may have gone
}

// tracked remembers whether the answer has started.
type tracked struct {
	http.ResponseWriter
	started bool
}

func (w *tracked) WriteHeader(status int) {
	w.started = w.started || status >= http.StatusOK // 1xx comes before the answer
	w.ResponseWriter.WriteHeader(status)
}

func (w *tracked) Write(body []byte) (int, error) {
	w.started = true
	return w.ResponseWriter.Write(body)
}

// FlushError sends what there is, and with it the status.
func (w *tracked) FlushError() error {
	w.started = true
	return http.NewResponseController(w.ResponseWriter).Flush()
}

// Unwrap lets http.ResponseController reach the rest of the original.
func (w *tracked) Unwrap() http.ResponseWriter { return w.ResponseWriter }

// recovered answers a crash. If the answer has started, it closes the connection instead: the client
// must not take half an answer, or an error after a 200, for a success.
func recovered(next http.Handler) http.Handler {
	return http.HandlerFunc(func(original http.ResponseWriter, r *http.Request) {
		w := &tracked{ResponseWriter: original}
		defer func() {
			cause := recover()
			if cause == nil {
				return
			}
			if err, ok := cause.(error); ok && errors.Is(err, http.ErrAbortHandler) {
				panic(cause) // somebody meant to close the connection
			}
			crash := fmt.Errorf("%v\n%s", cause, debug.Stack())
			if w.started {
				_ = newProblem(http.StatusInternalServerError, "crash in a started answer", crash) // to log it
				panic(http.ErrAbortHandler)
			}
			writeProblem(w, http.StatusInternalServerError, "crash", crash)
		}()
		next.ServeHTTP(w, r)
	})
}

// Invoice is what clients see of an invoice.
type Invoice struct {
	ID       string  `json:"id" format:"uuid"`
	Amount   int64   `json:"amount" doc:"In the currency's smallest unit"`
	Currency string  `json:"currency" minLength:"3" maxLength:"3"`
	Note     *string `json:"note"`
}

// InvoicePage is one page of the list.
type InvoicePage struct {
	Items      []Invoice `json:"items" nullable:"false"`
	NextCursor *string   `json:"next_cursor"`
}

type listInput struct {
	Limit  int    `query:"limit" default:"50" minimum:"1" maximum:"100"`
	Cursor string `query:"cursor"`
}

type listOutput struct{ Body InvoicePage }

type createInput struct {
	Key  string `header:"Idempotency-Key" required:"true" minLength:"1" maxLength:"255"`
	Body struct {
		Amount   int64  `json:"amount" minimum:"1"`
		Currency string `json:"currency" minLength:"3" maxLength:"3"`
	}
}

type createOutput struct{ Body Invoice }

// New returns the service's handler and its API description.
func New() (http.Handler, huma.API) {
	useProblem()
	mux := http.NewServeMux()
	config := huma.DefaultConfig("Billing", "1")
	config.DocsPath, config.OpenAPIPath, config.SchemasPath = "", "", "" // nothing public in production
	config.CreateHooks = nil                                             // no "$schema" field in each answer
	config.Components.SecuritySchemes = map[string]*huma.SecurityScheme{"bearer": {Type: "http", Scheme: "bearer"}}
	// ADAPT: this only says that a sign-in is needed. Add the check itself.
	config.Security = []map[string][]string{{"bearer": {}}}
	api := humago.New(mux, config)

	huma.Register(api, huma.Operation{
		OperationID: "invoices.list", Method: http.MethodGet, Path: "/v1/invoices",
		Errors: []int{http.StatusUnauthorized},
	}, func(context.Context, *listInput) (*listOutput, error) {
		return &listOutput{Body: InvoicePage{Items: []Invoice{}}}, nil
	})
	huma.Register(api, huma.Operation{
		OperationID: "invoices.create", Method: http.MethodPost, Path: "/v1/invoices",
		DefaultStatus: http.StatusCreated,
		// huma adds 422 and 500 itself, and leaves out the others that it sends for a body.
		Errors: []int{
			http.StatusBadRequest, http.StatusUnauthorized, http.StatusConflict,
			http.StatusRequestEntityTooLarge, http.StatusUnsupportedMediaType,
		},
	}, func(_ context.Context, in *createInput) (*createOutput, error) {
		return &createOutput{Body: Invoice{ID: "8e03978e-40d5-43e8-bc93-6894a57f9324", Amount: in.Body.Amount, Currency: in.Body.Currency}}, nil
	})
	mux.HandleFunc("/", func(w http.ResponseWriter, _ *http.Request) {
		writeProblem(w, http.StatusNotFound, "no such route") // also for another method
	})
	return recovered(mux), api
}

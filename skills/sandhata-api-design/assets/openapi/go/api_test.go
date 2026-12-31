package api

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"

	"github.com/danielgtaylor/huma/v2"
)

const good = `{"amount":1,"currency":"EUR"}`

func send(t *testing.T, method, path, body string, headers ...string) *httptest.ResponseRecorder {
	t.Helper()
	handler, _ := New()
	request := httptest.NewRequest(method, path, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Idempotency-Key", "k")
	for i := 0; i < len(headers); i += 2 {
		request.Header.Set(headers[i], headers[i+1])
	}
	answer := httptest.NewRecorder()
	handler.ServeHTTP(answer, request)
	return answer
}

func checkProblem(t *testing.T, answer *httptest.ResponseRecorder, status int) Problem {
	t.Helper()
	var problem Problem
	if err := json.Unmarshal(answer.Body.Bytes(), &problem); err != nil {
		t.Fatalf("not JSON: %s", answer.Body)
	}
	if answer.Code != status || problem.Status != status || problem.RequestID == "" {
		t.Errorf("got %d %s, want %d", answer.Code, answer.Body, status)
	}
	if kind := answer.Header().Get("Content-Type"); kind != "application/problem+json" {
		t.Errorf("content type is %q", kind)
	}
	if strings.Contains(answer.Body.String(), "hunter2") {
		t.Errorf("the answer repeats what was sent: %s", answer.Body)
	}
	return problem
}

func TestErrorsAreTheDocumentedOnes(t *testing.T) {
	t.Parallel()
	_, description := New()
	invoices := description.OpenAPI().Paths["/v1/invoices"]
	cases := map[string]struct {
		method, path, body string
		headers            []string
		status             int
		operation          *huma.Operation
	}{
		"unknown path":         {"GET", "/nothing", "", nil, 404, nil},
		"another method":       {"DELETE", "/v1/invoices", "", nil, 404, nil},
		"bad query":            {"GET", "/v1/invoices?limit=hunter2", "", nil, 422, invoices.Get},
		"over the limit":       {"GET", "/v1/invoices?limit=101", "", nil, 422, invoices.Get},
		"empty key":            {"POST", "/v1/invoices", good, []string{"Idempotency-Key", ""}, 422, invoices.Post},
		"nothing to pay":       {"POST", "/v1/invoices", `{"amount":0,"currency":"EUR"}`, nil, 422, invoices.Post},
		"bad field":            {"POST", "/v1/invoices", `{"amount":"hunter2","currency":"EUR"}`, nil, 422, invoices.Post},
		"broken JSON":          {"POST", "/v1/invoices", `{hunter2`, nil, 400, invoices.Post},
		"no body":              {"POST", "/v1/invoices", "", nil, 400, invoices.Post},
		"another content type": {"POST", "/v1/invoices", "hunter2", []string{"Content-Type", "text/csv"}, 415, invoices.Post},
		"too large":            {"POST", "/v1/invoices", strings.Repeat("9", 2_000_000), nil, 413, invoices.Post},
	}
	for name, c := range cases {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			checkProblem(t, send(t, c.method, c.path, c.body, c.headers...), c.status)
			if c.operation != nil && c.operation.Responses[strconv.Itoa(c.status)] == nil {
				t.Errorf("%d isn't in the contract", c.status)
			}
		})
	}
}

// Not parallel: it replaces the log of the whole process.
func TestACrashIsAnsweredAndLogged(t *testing.T) {
	var log bytes.Buffer
	before := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&log, nil)))
	defer slog.SetDefault(before)

	handler, api := New()
	huma.Get(api, "/crash", func(context.Context, *struct{}) (*listOutput, error) { panic("hunter2") })
	answer := httptest.NewRecorder()
	handler.ServeHTTP(answer, httptest.NewRequest("GET", "/crash", nil))
	first := checkProblem(t, answer, http.StatusInternalServerError)
	second := newProblem(http.StatusInternalServerError, "failed", errors.New("database down"))

	_ = newProblem(http.StatusConflict, "already refunded")

	id := second.(*Problem).RequestID //nolint:errcheck,forcetypeassert // it's our own type
	for _, text := range []string{first.RequestID, "hunter2", id, "database down", "already refunded"} {
		if !strings.Contains(log.String(), text) {
			t.Errorf("%q isn't in the log", text)
		}
	}
}

// On a real server: a recorder doesn't show that the connection closes.
func TestACrashInAStartedAnswerIsNoSuccess(t *testing.T) {
	t.Parallel()
	starts := map[string]func(http.ResponseWriter){
		"status":  func(w http.ResponseWriter) { w.WriteHeader(http.StatusOK) },
		"body":    func(w http.ResponseWriter) { _, _ = w.Write([]byte("half")) },
		"flushed": func(w http.ResponseWriter) { _ = http.NewResponseController(w).Flush() },
	}
	for name, start := range starts {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			server := httptest.NewServer(recovered(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				start(w)
				panic("crash")
			})))
			defer server.Close()
			answer, err := server.Client().Get(server.URL)
			if err != nil {
				return // closed before anything arrived
			}
			defer answer.Body.Close() //nolint:errcheck // read to the end below
			if body, err := io.ReadAll(answer.Body); err == nil {
				t.Errorf("a complete answer: %d %s", answer.StatusCode, body)
			}
		})
	}
}

func TestAnAbortedAnswerStaysAborted(t *testing.T) {
	t.Parallel()
	defer func() {
		if err, ok := recover().(error); !ok || !errors.Is(err, http.ErrAbortHandler) {
			t.Errorf("got %v", err)
		}
	}()
	abort := http.HandlerFunc(func(http.ResponseWriter, *http.Request) { panic(http.ErrAbortHandler) })
	recovered(abort).ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("GET", "/", nil))
}

func TestTheContractHasEveryOperation(t *testing.T) {
	t.Parallel()
	_, description := New()
	invoices := description.OpenAPI().Paths["/v1/invoices"]
	if invoices == nil || invoices.Get == nil || invoices.Post == nil {
		t.Error("an operation is missing")
	}
}

func TestAProblemIsAnError(t *testing.T) {
	t.Parallel()
	if text := newProblem(http.StatusNotFound, "secret").Error(); text != "Not Found" {
		t.Errorf("got %q", text)
	}
}

func TestAValidRequestWorks(t *testing.T) {
	t.Parallel()
	want := `{"items":[],"next_cursor":null}`
	if answer := send(t, "GET", "/v1/invoices", ""); strings.TrimSpace(answer.Body.String()) != want {
		t.Errorf("got %d %s", answer.Code, answer.Body)
	}
	if answer := send(t, "POST", "/v1/invoices", good); answer.Code != http.StatusCreated {
		t.Errorf("got %d %s", answer.Code, answer.Body)
	}
}

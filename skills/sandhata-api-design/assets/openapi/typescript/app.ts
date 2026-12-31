import swagger from "@fastify/swagger";
import Fastify, { type FastifyReply, type FastifyRequest } from "fastify";
import { randomUUID } from "node:crypto";
import { STATUS_CODES } from "node:http";
import type { Writable } from "node:stream";
import {
  jsonSchemaTransform,
  jsonSchemaTransformObject,
  serializerCompiler,
  validatorCompiler,
  type ZodTypeProvider,
} from "fastify-type-provider-zod";
import { stdSerializers } from "pino";
import { z } from "zod";

const Problem = z.object({
  type: z.string(),
  title: z.string(),
  status: z.int(),
  request_id: z.string(),
});
z.globalRegistry.add(Problem, { id: "Problem" });
const problem = { "application/problem+json": { schema: Problem } };
const errors = {
  "4xx": { description: "The request can't be carried out", content: problem },
  "5xx": { description: "Something went wrong on our side", content: problem },
};
const Invoice = z.object({
  id: z.uuid(),
  amount: z.int(),
  currency: z.string().length(3),
  note: z.string().nullable(),
});
z.globalRegistry.add(Invoice, { id: "Invoice" });
const InvoicePage = z.object({ items: z.array(Invoice), next_cursor: z.string().nullable() });
z.globalRegistry.add(InvoicePage, { id: "InvoicePage" });

/** Throw this for an error that the client should act on, or a 502 when a provider fails.
 * The client gets the status. The message goes to the log, so leave personal data out of it. */
export class RefusedError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Fastify's own refusals and ours keep their status. A provider's 401 isn't our client's 401. */
function explain(error: unknown): { status: number; reason: string } {
  if (error instanceof RefusedError) return { status: error.status, reason: error.message };
  if (error instanceof Error && "code" in error && "statusCode" in error) {
    const status = Number(error.statusCode);
    const reason = String(error.code);
    // Its message can hold a value that was sent. The code says enough.
    if (reason.startsWith("FST_") && status >= 400 && status < 500) return { status, reason };
  }
  return { status: 500, reason: "unexpected error" };
}

function answerError(error: unknown, request: FastifyRequest, reply: FastifyReply) {
  const { status, reason } = explain(error);
  // The log line has the same request ID, so what a client reports can be found.
  if (status >= 500) request.log.error({ status, err: error }, reason);
  else request.log.info({ status, reason }, "request refused");
  const title = STATUS_CODES[status] ?? "Error";
  return reply
    .code(status)
    .type("application/problem+json")
    .send({ type: "about:blank", title, status, request_id: request.id });
}

/** The defaults log too much: the full URL and the caller's address, and every property of an error.
 * An HTTP client's error carries the request that failed, with our key to the provider. */
const serializers = {
  req: (request: FastifyRequest) => ({ method: request.method, route: request.routeOptions.url }),
  err: (error: unknown) => {
    if (!(error instanceof Error)) return { type: typeof error, message: "", stack: "" };
    const { type, message, stack } = stdSerializers.err(error);
    return { type, message, stack };
  },
};

/** Pass false for no log, or a stream to write it to. */
export async function buildApp(log: false | { stream?: Writable } = {}) {
  const app = Fastify({
    logger: log && { ...log, serializers },
    genReqId: () => randomUUID(),
    // For example a URL that can't be read
    frameworkErrors: (error, request, reply) => {
      void answerError(error, request, reply);
    },
  }).withTypeProvider<ZodTypeProvider>();
  app.setValidatorCompiler(validatorCompiler);
  app.setSerializerCompiler(serializerCompiler);
  app.setErrorHandler(answerError);
  app.setNotFoundHandler((request, reply) =>
    answerError(new RefusedError(404, "no such route"), request, reply),
  );
  await app.register(swagger, {
    openapi: {
      openapi: "3.1.0",
      info: { title: "Billing", version: "1" },
      components: { securitySchemes: { bearer: { type: "http", scheme: "bearer" } } },
      security: [{ bearer: [] }], // ADAPT: this only says so. Add the check itself
    },
    transform: jsonSchemaTransform,
    transformObject: jsonSchemaTransformObject,
  });
  // In `after`, because the plugin only sees routes that are registered once it has loaded.
  app.after(() => {
    app.withTypeProvider<ZodTypeProvider>().get(
      "/v1/invoices",
      {
        schema: {
          operationId: "invoices.list",
          querystring: z.object({
            limit: z.coerce.number().int().min(1).max(100).default(50),
            cursor: z.string().optional(),
          }),
          response: { 200: InvoicePage, ...errors },
        },
      },
      () => ({ items: [], next_cursor: null }),
    );
    app.withTypeProvider<ZodTypeProvider>().post(
      "/v1/invoices",
      {
        schema: {
          operationId: "invoices.create",
          headers: z.object({ "idempotency-key": z.string().min(1).max(255) }),
          body: z.object({ amount: z.int().positive(), currency: z.string().length(3) }),
          response: { 201: Invoice, ...errors },
        },
      },
      async (request, reply) =>
        reply.code(201).send({
          id: crypto.randomUUID(),
          amount: request.body.amount,
          currency: request.body.currency,
          note: null,
        }),
    );
  });
  return app;
}

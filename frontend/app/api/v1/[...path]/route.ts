import { NextResponse, type NextRequest } from "next/server";

const requestIdPattern = /^[A-Za-z0-9._-]{1,64}$/;
type AllowedMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

type ProxyContext = { params: Promise<{ path: string[] }> };

function requestIdFor(request: NextRequest): string {
  const candidate = request.headers.get("x-request-id") ?? "";
  return requestIdPattern.test(candidate) ? candidate : crypto.randomUUID();
}

function proxyError(requestId: string, status: number, code: string, message: string) {
  return NextResponse.json(
    { error: { code, message, details: null }, request_id: requestId },
    { status, headers: { "X-Request-ID": requestId, "Cache-Control": "no-store" } },
  );
}

async function proxy(request: NextRequest, context: ProxyContext) {
  const requestId = requestIdFor(request);
  const { path } = await context.params;

  if (path.some((segment) => segment === "." || segment === ".." || !/^[A-Za-z0-9._~-]+$/.test(segment))) {
    return proxyError(requestId, 400, "invalid_input", "The API path is invalid.");
  }

  let upstreamUrl: URL;
  try {
    const baseUrl = new URL(process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000");
    if (baseUrl.protocol !== "http:" && baseUrl.protocol !== "https:") {
      throw new Error("Unsupported backend protocol");
    }
    upstreamUrl = new URL(
      `/api/v1/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`,
      baseUrl,
    );
  } catch {
    return proxyError(requestId, 500, "configuration_error", "The backend API is not configured correctly.");
  }

  const headers = new Headers({ "X-Request-ID": requestId });
  for (const name of ["accept", "content-type", "idempotency-key", "if-match"] as const) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  try {
    const method = request.method as AllowedMethod;
    const longRunningWorkflowRequest =
      method === "POST" &&
      path.length === 3 &&
      ((path[0] === "ideas" && path[2] === "evaluations") ||
        (path[0] === "revision-drafts" && path[2] === "confirm"));
    const upstream = await fetch(upstreamUrl, {
      method,
      headers,
      ...(method === "GET" || method === "DELETE" ? {} : { body: await request.arrayBuffer() }),
      cache: "no-store",
      signal: AbortSignal.timeout(longRunningWorkflowRequest ? 180_000 : 15_000),
    });
    const responseHeaders = new Headers({
      "X-Request-ID": upstream.headers.get("x-request-id") ?? requestId,
      "Cache-Control": "no-store",
    });
    const contentType = upstream.headers.get("content-type");
    if (contentType) responseHeaders.set("Content-Type", contentType);
    const etag = upstream.headers.get("etag");
    if (etag) responseHeaders.set("ETag", etag);
    return new NextResponse(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return proxyError(requestId, 503, "service_unavailable", "The backend API is unavailable.");
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;

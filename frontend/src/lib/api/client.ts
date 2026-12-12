import createClient, { type Middleware } from "openapi-fetch";

import { clearSession, getToken } from "@/lib/auth";
import type { components, paths } from "@/lib/api/schema";

export type Schemas = components["schemas"];
export type Run = Schemas["RunOut"];
export type Results = Schemas["ResultsOut"];
export type Trade = Schemas["TradeOut"];
export type Strategy = Schemas["StrategyOut"];
export type StrategyDetail = Schemas["StrategyDetail"];
export type Problem = Schemas["Problem"];
export type Validation = Schemas["ValidationOut"];
export type AiProposal = Schemas["AiStrategyOut"];
export type Optimisation = Schemas["OptimisationOut"];
export type KiteStatus = Schemas["KiteStatusOut"];
export type OptimisationIn = Schemas["OptimisationIn"];
export type Trial = Schemas["TrialOut"];
export type Quote = Schemas["QuoteOut"];
export type StocksQuery = NonNullable<paths["/instruments"]["get"]["parameters"]["query"]>;
export type PricesQuery = paths["/market/prices"]["get"]["parameters"]["query"];

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const auth: Middleware = {
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ response, request }) {
    if (response.status === 401 && !new URL(request.url).pathname.startsWith("/auth/")) {
      clearSession(); // the app shell sends the user to /login
    }
    return response;
  },
};

export const api = createClient<paths>({ baseUrl: API_URL });
api.use(auth);

/** An API error with the server's message (and validation problems, when there are any). */
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public problems: Problem[] = [],
  ) {
    super(message);
  }
}

type Detail = string | { message?: string; errors?: Problem[] } | { msg: string; loc: unknown[] }[];

export function toApiError(error: unknown, status: number): ApiError {
  const detail = (error as { detail?: Detail } | undefined)?.detail;
  if (typeof detail === "string") return new ApiError(detail, status);
  if (Array.isArray(detail)) {
    return new ApiError(
      detail.map((d) => `${d.loc.slice(1).join(".")}: ${d.msg}`).join("; "),
      status,
    );
  }
  if (detail && typeof detail === "object") {
    return new ApiError(detail.message ?? "request failed", status, detail.errors ?? []);
  }
  return new ApiError(`request failed (${status})`, status);
}

/** Unwrap an openapi-fetch result: the data, or a thrown ApiError. */
export async function call<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await promise;
  if (error !== undefined || !response.ok) throw toApiError(error, response.status);
  return data as T;
}

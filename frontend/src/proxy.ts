import { NextResponse, type NextRequest } from "next/server";

/**
 * Where the API isn't reachable from the browser (e.g. on Render, where it sits on the private
 * network), the app is built with NEXT_PUBLIC_API_URL=/api and this forwards /api/... to the
 * API at API_HOSTPORT (host:port). Without API_HOSTPORT (local development) it does nothing.
 */
export function proxy(request: NextRequest) {
  const hostport = process.env.API_HOSTPORT;
  if (!hostport) return NextResponse.next();
  const { pathname, search } = request.nextUrl;
  const path = pathname.replace(/^\/api/, "") || "/";
  return NextResponse.rewrite(new URL(path + search, `http://${hostport}`));
}

export const config = { matcher: "/api/:path*" };

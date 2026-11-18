// The browser always calls /backend/*. Next forwards that to lane B's API
// (NEXT_PUBLIC_API_URL, default http://localhost:8000), so no CORS is needed.
// NEXT_PUBLIC_API_URL=mock serves the same shapes from fixtures/canned.json.
const api = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    return [{ source: "/backend/:path*", destination: api === "mock" ? "/mock/:path*" : `${api}/:path*` }];
  },
};

export default nextConfig;

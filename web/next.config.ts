import type { NextConfig } from "next";

// Em produção, o Nginx encaminha a API. No desenvolvimento local, o Next faz esse papel.
const backend = process.env.BACKEND_URL;

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    if (!backend) return [];
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/_allauth/:path*", destination: `${backend}/_allauth/:path*` },
    ];
  },
};

export default config;

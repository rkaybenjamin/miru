import type { NextConfig } from "next";

// La web llama a /api/... en su mismo dominio y Next.js lo reenvía a la API.
// Así el navegador ve un solo origen: la cookie de sesión funciona sin CORS.
const API_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
};

export default nextConfig;

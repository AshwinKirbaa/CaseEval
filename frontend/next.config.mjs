import { fileURLToPath } from 'node:url';
const backend = process.env.DSIA_BACKEND_URL || 'http://127.0.0.1:8000';
const config = {
  outputFileTracingRoot: fileURLToPath(new URL('.', import.meta.url)),
  async rewrites() { return [{source: '/api/:path*', destination: backend + '/api/:path*'}]; }
};
export default config;

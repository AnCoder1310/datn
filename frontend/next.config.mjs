import { env } from 'node:process';
import { fileURLToPath } from 'node:url';

const baseConfig = {
  turbopack: { root: fileURLToPath(new URL('.', import.meta.url)) },
  allowedDevOrigins: ['127.0.0.1', '*.ngrok-free.app', '*.ngrok-free.dev', '*.ngrok.app'],
  env: {
    NEXT_PUBLIC_STANDALONE_COPILOT_ENABLED:
      env.NEXT_PUBLIC_STANDALONE_COPILOT_ENABLED ?? env.VITE_STANDALONE_COPILOT_ENABLED ?? 'false',
    NEXT_PUBLIC_CUSTOMER_REPLY_SUGGESTIONS_ENABLED:
      env.NEXT_PUBLIC_CUSTOMER_REPLY_SUGGESTIONS_ENABLED ?? env.VITE_CUSTOMER_REPLY_SUGGESTIONS_ENABLED ?? '',
  },
};

function backendOrigin() {
  if (env.VERCEL === '1' && !env.RENDER_BACKEND_URL) {
    throw new Error('Set RENDER_BACKEND_URL to the public HTTPS FastAPI origin on Vercel.');
  }
  const value = env.RENDER_BACKEND_URL || env.AI_SALE_BACKEND_UPSTREAM || 'http://127.0.0.1:8000';
  const url = new URL(value);
  const allowedProtocols = env.RENDER_BACKEND_URL ? ['https:'] : ['http:', 'https:'];
  if (!allowedProtocols.includes(url.protocol) || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('The FastAPI upstream must be an HTTP origin, or an HTTPS origin for RENDER_BACKEND_URL.');
  }
  return url.origin;
}

export default function nextConfig() {
  if (env.AI_SALE_STATIC_EXPORT === '1') {
    return { ...baseConfig, output: 'export', images: { unoptimized: true } };
  }

  const backend = backendOrigin();
  return {
    ...baseConfig,
    experimental: { proxyTimeout: 190_000 },
    async rewrites() {
      return [
        { source: '/api/:path*', destination: `${backend}/api/:path*` },
        { source: '/health', destination: `${backend}/health` },
        { source: '/ready', destination: `${backend}/ready` },
      ];
    },
  };
}

import test from 'node:test';
import assert from 'node:assert/strict';

async function configWith(environment) {
  for (const name of ['DEEPANALYZE_INTERNAL_BACKEND_URL', 'NEXT_PUBLIC_BACKEND_URL', 'DEEPANALYZE_INTERNAL_FILE_SERVER_BASE', 'NEXT_PUBLIC_FILE_SERVER_BASE']) delete process.env[name];
  Object.assign(process.env, environment);
  const module = await import(`../demo/chat/frontend/next.config.mjs?case=${Math.random()}`);
  return module.default.rewrites();
}

test('relative browser file base must never create a rewrite loop', async () => {
  const routes = await configWith({NEXT_PUBLIC_FILE_SERVER_BASE: '/workspace-files'});
  assert.equal(routes.find(route => route.source === '/workspace-files/:path*').destination,
    'http://127.0.0.1:8200/workspace-files/:path*');
});

test('Docker file route shares the backend root and preserves encoded path', async () => {
  const routes = await configWith({DEEPANALYZE_INTERNAL_FILE_SERVER_BASE: 'http://127.0.0.1:8200/workspace-files/'});
  assert.equal(routes.find(route => route.source === '/workspace-files/:path*').destination,
    'http://127.0.0.1:8200/workspace-files/:path*');
});

test('relative internal settings cannot turn API and files into self rewrites', async () => {
  const routes = await configWith({DEEPANALYZE_INTERNAL_BACKEND_URL: '/', DEEPANALYZE_INTERNAL_FILE_SERVER_BASE: '/workspace-files'});
  assert.equal(routes.find(route => route.source === '/v1/:path*').destination, 'http://127.0.0.1:8200/v1/:path*');
  assert.equal(routes.find(route => route.source === '/workspace-files/:path*').destination, 'http://127.0.0.1:8200/workspace-files/:path*');
});

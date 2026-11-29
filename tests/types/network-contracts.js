/** Compile-only network client contract fixtures. */
import {
  HttpClient, ActionClient, SocketClient, NetworkError, createScope, networkPlugin,
} from '../../src/teloce/runtime/network.js';

const http = new HttpClient({
  baseURL: 'https://api.test',
  fetch: async (url, init) => new Response(null, { status: 204 }),
  retry: { retries: 2, delay: 10, factor: 2, maxDelay: 100 },
});
const response = await http.get('/x', { params: { page: 1 }, timeout: 100 });
response.data;
http.useRequestInterceptor(request => request);
http.useResponseInterceptor(result => result);
http.useErrorInterceptor(error => error);
// @ts-expect-error HTTP methods are strings.
http.request({ method: 42 });
// @ts-expect-error Retry delays are numeric.
new HttpClient({ retry: { delay: 'soon' } });

const action = new ActionClient({ fetch: async () => new Response(null, { status: 204 }) });
await action.call('todos.list', { page: 1 }, { cache: { ttl: 100 }, idempotent: true });
action.invalidate('todos.*');
const resource = action.resource('todos.list', () => ({ page: 1 }), { immediate: false });
resource.data();
await resource.refresh();
resource.dispose();
// @ts-expect-error Actions accept an optional data payload.
await action.call('x', 1, 2, 3);

const socket = new SocketClient({ url: 'wss://api.test/events', reconnect: { delay: 10 } });
socket.subscribe('orders', data => data);
socket.publish('orders', { id: 1 });
socket.close();
// @ts-expect-error Socket URLs are strings.
new SocketClient({ url: 42 });

const scope = createScope({ http, action });
scope.track(() => {});
scope.dispose();
networkPlugin.install({});
const error = new NetworkError('boom', 'network');
error.code.toUpperCase();

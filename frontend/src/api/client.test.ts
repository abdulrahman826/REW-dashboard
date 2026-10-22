import { ApiError, NetworkError, api, parseContentDisposition, setUnauthorizedHandler } from './client';

type Reply = { status?: number; body?: unknown; headers?: Record<string, string>; text?: string };

function reply({ status = 200, body, headers = {}, text }: Reply): Response {
  const payload = text ?? (body === undefined ? '' : JSON.stringify(body));
  return new Response(status === 204 ? null : payload, {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

function stubFetch(...replies: (Reply | Error)[]) {
  const fn = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => {
    const next = replies.shift();
    if (!next) throw new Error('unexpected fetch');
    if (next instanceof Error) throw next;
    return reply(next);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setUnauthorizedHandler(null);
});

describe('requests', () => {
  it('prefixes /api, sends same-origin credentials and drops empty params', async () => {
    const fetchFn = stubFetch({ body: { items: [], total: 0 } });
    const out = await api.get('/jobs', { q: 'abc', status: undefined, start: '', offset: 0, flag: true });
    expect(out).toEqual({ items: [], total: 0 });
    const [url, init] = fetchFn.mock.calls[0]!;
    expect(url).toBe('/api/jobs?q=abc&offset=0&flag=true');
    expect(init?.credentials).toBe('same-origin');
    expect(init?.method).toBe('GET');
  });

  it('sends the Idempotency-Key header only when a key is given', async () => {
    const ok = { body: { ok: true } };
    const fetchFn = stubFetch(ok, ok);
    await api.post('/x', { a: 1 }, { idempotencyKey: 'key-1' });
    await api.post('/x', { a: 1 });
    const header = (i: number) =>
      (fetchFn.mock.calls[i]![1]!.headers as Record<string, string>)['Idempotency-Key'];
    expect(header(0)).toBe('key-1');
    expect(header(1)).toBeUndefined();
  });

  it('sends JSON bodies with the right method', async () => {
    const ok = { body: { ok: true } };
    const fetchFn = stubFetch(ok, ok, ok, ok);
    await api.post('/x', { a: 1 });
    await api.put('/x', { a: 2 });
    await api.patch('/x', { a: 3 });
    await api.delete('/x');
    const calls = fetchFn.mock.calls.map(([, init]) => [init?.method, init?.body]);
    expect(calls).toEqual([
      ['POST', '{"a":1}'],
      ['PUT', '{"a":2}'],
      ['PATCH', '{"a":3}'],
      ['DELETE', undefined],
    ]);
    expect((fetchFn.mock.calls[0]![1]!.headers as Record<string, string>)['Content-Type']).toBe(
      'application/json',
    );
  });
});

describe('error mapping', () => {
  it('maps a string detail', async () => {
    stubFetch({ status: 409, body: { detail: 'name already exists' } });
    const err = await api.post('/customers', {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, detail: 'name already exists', message: 'name already exists' });
  });

  it('maps the 422 shape {detail, errors:[{field,message}]} to a message and per-field errors', async () => {
    stubFetch({
      status: 422,
      body: {
        detail: 'width_in: must be greater than 0',
        errors: [
          { field: 'width_in', message: 'must be greater than 0' },
          { field: 'pieces', message: 'is required' },
          { field: 'pieces', message: 'must be at least 1' },
        ],
      },
    });
    const err = (await api.post('/jobs', {}).catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(422);
    expect(err.detail).toBe('width_in: must be greater than 0');
    // the first message of a field wins
    expect(err.fieldErrors).toEqual({ width_in: 'must be greater than 0', pieces: 'is required' });
  });

  it('a 422 with only a detail string (rule checked after parsing) has no field errors', async () => {
    stubFetch({ status: 422, body: { detail: 'default rates have not been set by the owner' } });
    const err = (await api.post('/jobs', {}).catch((e: unknown) => e)) as ApiError;
    expect(err.detail).toBe('default rates have not been set by the owner');
    expect(err.fieldErrors).toBeUndefined();
  });

  it('ignores malformed entries in errors', async () => {
    stubFetch({
      status: 422,
      body: { detail: 'x: y', errors: [null, { field: 3 }, { field: 'a', message: 'bad' }] },
    });
    const err = (await api.post('/jobs', {}).catch((e: unknown) => e)) as ApiError;
    expect(err.fieldErrors).toEqual({ a: 'bad' });
  });

  it('falls back to a generic message when the body is not JSON', async () => {
    stubFetch({ status: 500, text: '<html>oops</html>' });
    const err = (await api.get('/x').catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(500);
    expect(err.detail).toMatch(/server error/i);
  });

  it('reads Retry-After on 429', async () => {
    stubFetch({
      status: 429,
      body: { detail: 'too many attempts, try again later' },
      headers: { 'Retry-After': '120' },
    });
    const err = (await api
      .post('/login', { username: 'a', password: 'b' })
      .catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(429);
    expect(err.retryAfter).toBe(120);
  });

  it('returns undefined for 204', async () => {
    stubFetch({ status: 204 });
    expect(await api.delete('/x')).toBeUndefined();
  });
});

describe('network failures', () => {
  it('turns a rejected fetch into a NetworkError with the shop message', async () => {
    stubFetch(new TypeError('Failed to fetch'));
    const err = await api.get('/jobs').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(NetworkError);
    expect((err as Error).message).toBe(
      'Cannot reach the server - check that the RINAAZ computer is on and you are on the shop network',
    );
  });

  it('aborts after 10 seconds and reports a NetworkError', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
          }),
      ),
    );
    const pending = api.get('/jobs').catch((e: unknown) => e);
    let settled = false;
    void pending.then(() => (settled = true));
    await vi.advanceTimersByTimeAsync(9_999);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(2);
    const err = (await pending) as NetworkError;
    expect(err).toBeInstanceOf(NetworkError);
    expect(err.timedOut).toBe(true);
    expect(err.message).toMatch(/too long/i);
  });
});

describe('401 handling', () => {
  it('calls the unauthorized handler and still throws', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    stubFetch({ status: 401, body: { detail: 'login required' } });
    const err = (await api.get('/jobs').catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(401);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it('does not call the handler for /login (wrong password)', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    stubFetch({ status: 401, body: { detail: 'wrong username or password' } });
    const err = (await api
      .post('/login', { username: 'a', password: 'b' })
      .catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(401);
    expect(handler).not.toHaveBeenCalled();
  });

  it('does not call the handler when the caller opts out (session bootstrap)', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    stubFetch({ status: 401, body: { detail: 'login required' } });
    await api.get('/me', undefined, { redirectOn401: false }).catch(() => undefined);
    expect(handler).not.toHaveBeenCalled();
  });
});

describe('download', () => {
  it('returns the blob and the filename from Content-Disposition', async () => {
    const fetchFn = stubFetch({
      text: 'binary',
      headers: {
        'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'Content-Disposition': 'attachment; filename=orders-20261021.xlsx',
      },
    });
    const out = await api.download('/export/orders.xlsx', { status: 'DUE' });
    expect(out.filename).toBe('orders-20261021.xlsx');
    expect(await out.blob.text()).toBe('binary');
    expect(fetchFn.mock.calls[0]![0]).toBe('/api/export/orders.xlsx?status=DUE');
  });

  it('falls back to a default name and still raises API errors', async () => {
    stubFetch({ text: 'x', headers: {} });
    expect((await api.download('/export/dues.xlsx')).filename).toBe('download');
    stubFetch({ status: 403, body: { detail: 'owner only' } });
    await expect(api.download('/export/dues.xlsx')).rejects.toMatchObject({
      status: 403,
      detail: 'owner only',
    });
  });
});

describe('parseContentDisposition', () => {
  it.each([
    ['attachment; filename=orders-20261021.xlsx', 'orders-20261021.xlsx'],
    [
      'attachment; filename="statement-Test Customer A-20261021.xlsx"',
      'statement-Test Customer A-20261021.xlsx',
    ],
    ["attachment; filename*=UTF-8''report%20a.xlsx", 'report a.xlsx'],
    ['attachment; filename="old.xlsx"; filename*=UTF-8\'\'new.xlsx', 'new.xlsx'],
    ['attachment', null],
    [null, null],
  ])('%s', (header, expected) => {
    expect(parseContentDisposition(header)).toBe(expected);
  });
});

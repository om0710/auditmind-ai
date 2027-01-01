export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function toError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const fields = body?.errors?.map((e: { field: string; message: string }) => `${e.field}: ${e.message}`);
  const message = fields?.join("; ") || body?.detail || body?.title || `Request failed (${response.status})`;
  return new ApiError(response.status, message);
}

type Init = { method?: string; body?: unknown };

async function request(path: string, init: Init): Promise<Response> {
  const form = init.body instanceof FormData;
  const send = () =>
    fetch(path, {
      method: init.method ?? "GET",
      headers: init.body !== undefined && !form ? { "Content-Type": "application/json" } : {},
      body: init.body === undefined ? undefined : form ? (init.body as FormData) : JSON.stringify(init.body),
    });
  const response = await send();
  if (!response.ok) throw await toError(response);
  return response;
}

export async function api<T>(path: string, init: Init = {}): Promise<T> {
  const response = await request(path, init);
  return response.status === 204 ? (undefined as T) : response.json();
}

// Server-sent events, read directly from the response stream.
export async function follow(path: string, onEvent: (type: string, data: Record<string, unknown>) => void) {
  const reader = (await request(path, {})).body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop()!;
    for (const block of blocks) {
      const type = block.match(/^event: (.*)$/m)?.[1];
      const data = block.match(/^data: (.*)$/m)?.[1];
      if (type && data) onEvent(type, JSON.parse(data));
    }
  }
}

// Fetch first, so a failed download shows an error instead of saving it.
export async function download(path: string, filename: string) {
  const url = URL.createObjectURL(await (await request(path, {})).blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  link.click();
  URL.revokeObjectURL(url);
}

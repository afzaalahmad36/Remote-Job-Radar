// Server-side only: reading what the browser sent, with a size limit.

export const MAX_BODY_BYTES = 16 * 1024;

export interface Credentials {
  email: string;
  password: string;
}

export type Refusal = { ok: false; status: number; code: string };
export type BodyResult = { ok: true; credentials: Credentials } | Refusal;

const refused = (status: number): Refusal => ({ ok: false, status, code: "bad_request" });

/** The body, or null if it is longer than the limit. Kept in memory, counted while it arrives. */
export async function readLimited(
  request: Request,
  maxBytes: number,
): Promise<Uint8Array<ArrayBuffer> | null> {
  if (Number(request.headers.get("content-length")) > maxBytes) return null; // no need to read
  const chunks: Uint8Array[] = [];
  let size = 0;
  // A `Content-Length` header can be missing or wrong, so the bytes themselves are counted.
  const reader = request.body?.getReader();
  while (reader) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > maxBytes) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

/** The media type of the request, without parameters such as the charset. */
export function mediaType(request: Request): string {
  return request.headers.get("content-type")?.split(";")[0]?.trim().toLowerCase() ?? "";
}

export type FieldsResult<K extends string> = { ok: true; values: Record<K, string> } | Refusal;

/**
 * The named fields of a JSON body, each a string, and nothing else: an extra field is dropped, so
 * the browser cannot add something to the call that we make. The API checks what the values say.
 */
export async function readStrings<K extends string>(
  request: Request,
  names: readonly K[],
): Promise<FieldsResult<K>> {
  if (mediaType(request) !== "application/json") return refused(415); // also a CSRF barrier
  const bytes = await readLimited(request, MAX_BODY_BYTES);
  if (bytes === null) return refused(413);
  let body: unknown;
  try {
    body = JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return refused(400);
  }
  const given = (typeof body === "object" && body !== null ? body : {}) as Record<string, unknown>;
  const values = {} as Record<K, string>;
  for (const name of names) {
    const value = given[name];
    if (typeof value !== "string") return refused(400);
    values[name] = value;
  }
  return { ok: true, values };
}

/** Email and password from a JSON body. The API checks their format and length. */
export async function readCredentials(request: Request): Promise<BodyResult> {
  // Also a second CSRF barrier: another site's plain form cannot send this content type.
  if (mediaType(request) !== "application/json") return refused(415);
  const bytes = await readLimited(request, MAX_BODY_BYTES);
  if (bytes === null) return refused(413);
  let body: unknown;
  try {
    body = JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return refused(400);
  }
  const { email, password } = (body ?? {}) as Partial<Record<keyof Credentials, unknown>>;
  if (typeof email !== "string" || typeof password !== "string") return refused(400);
  return { ok: true, credentials: { email, password } }; // nothing else is passed on
}

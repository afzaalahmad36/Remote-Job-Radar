// Browser side: one call to our own `/api` routes. Every signed-in page goes through here, so a
// lost session is recognised the same way everywhere.

export type ApiResult<T> =
  | { kind: "ok"; data: T } // `data` is undefined for an answer without a body (204)
  | { kind: "signed_out"; signIn: string } // where to send the user
  // `code` null: no answer, or one we cannot read. `message` only for CV upload errors.
  | { kind: "error"; code: string | null; message?: string };

interface Init {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  signal?: AbortSignal;
  body?: BodyInit;
  contentType?: string;
}

async function problem(response: Response): Promise<{ code: string | null; message?: string }> {
  try {
    const body = (await response.json()) as { code?: unknown; message?: unknown };
    return {
      code: typeof body.code === "string" ? body.code : null,
      message: typeof body.message === "string" ? body.message : undefined,
    };
  } catch {
    return { code: null };
  }
}

/**
 * `data` is typed by the caller, from `openapi.json`. Never throws, except when `signal` aborts:
 * the page that asked is gone, and there is nothing to show.
 */
export async function callOurApi<T>(
  path: `/api/v1/${string}`,
  { contentType, ...init }: Init = {},
): Promise<ApiResult<T>> {
  const headers = contentType ? { "Content-Type": contentType } : undefined;
  try {
    const response = await fetch(path, { ...init, ...(headers && { headers }), cache: "no-store" });
    if (response.ok) {
      const data = response.status === 204 ? undefined : await response.json();
      return { kind: "ok", data: data as T };
    }
    const { code, message } = await problem(response);
    if (response.status !== 401) return { kind: "error", code, message };
    const signIn = code === "session_ended" ? "/login?notice=session_ended" : "/login";
    return { kind: "signed_out", signIn };
  } catch (error) {
    if (init.signal?.aborted) throw error;
    return { kind: "error", code: null };
  }
}

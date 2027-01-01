export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly details: unknown,
  ) {
    super(message);
  }
}

type Options = { method?: string; json?: unknown; form?: FormData };

/** Call the backend. Errors carry the message the API wrote for people. */
export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const body = options.form ?? (options.json === undefined ? undefined : JSON.stringify(options.json));
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: options.method ?? (body === undefined ? "GET" : "POST"),
      body,
      headers: options.json === undefined ? undefined : { "Content-Type": "application/json" },
    });
  } catch {
    throw new ApiError("The server cannot be reached. Check your connection.", 0, "offline", null);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = data?.error;
    const first = Array.isArray(error?.details) ? error.details[0] : null;
    const message =
      error?.code === "validation_failed" && first?.message
        ? `${String(first.field).split(".").pop()}: ${first.message}`
        : (error?.message ?? "The server is not answering. Is the backend running?");
    throw new ApiError(message, response.status, error?.code ?? "unknown", error?.details ?? null);
  }
  return data as T;
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong.";

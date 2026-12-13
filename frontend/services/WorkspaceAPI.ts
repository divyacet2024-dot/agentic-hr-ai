import { authenticatedFetch } from "./authenticatedFetch";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class WorkspaceAPIError extends Error {
  constructor(message: string, public readonly status: number, public readonly path: string) {
    super(message);
    this.name = "WorkspaceAPIError";
  }
}

export async function workspaceRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await authenticatedFetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch {
    throw new WorkspaceAPIError("The backend could not be reached. Check that the API is running and try again.", 0, path);
  }
  if (!response.ok) {
    let detail = "";
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : body.detail?.message || body.message || "";
    } catch {
      // Use the HTTP status only; response bodies may not be JSON.
    }
    const message = response.status === 404 && path.startsWith("/api/demo/")
      ? "The running backend does not have the demo routes loaded. Restart the backend and try again."
      : response.status === 404
        ? `This backend feature is not available yet (${path}).`
      : response.status === 501
        ? `This backend feature is not implemented yet (${path}).`
        : detail || `The request failed with HTTP ${response.status}.`;
    throw new WorkspaceAPIError(message, response.status, path);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  const columns = Array.from(new Set(rows.flatMap((row) => Object.keys(row))));
  const escape = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const csv = [columns.map(escape).join(","), ...rows.map((row) => columns.map((column) => escape(row[column])).join(","))].join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

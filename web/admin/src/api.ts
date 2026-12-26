export interface Session {
  authenticated: boolean;
  csrf?: string;
}

export interface VerifiedAccount {
  owner: string;
  permissions: string[];
  version: string;
}

export interface Connection extends VerifiedAccount {
  id: string;
  label: string;
  host: string;
  enabled: boolean;
  revision: number;
}

export interface Link {
  id: string;
  subject: string;
  client_id: string;
  connection_id: string;
  capabilities: string[];
  enabled: boolean;
  revision: number;
}

export interface Activity {
  action: string;
  target: string;
  at: string;
}

export interface LocalUser {
  subject: string;
  username: string;
  enabled: boolean;
}

export interface Accounts {
  users?: LocalUser[];
  connections: Connection[];
  links: Link[];
  activity: Activity[];
}

export type Api = <T>(path: string, method?: "GET" | "POST" | "DELETE", body?: object) => Promise<T>;

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export function createApi(csrf?: string): Api {
  return async <T>(path: string, method = "GET", body?: object): Promise<T> => {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (csrf && method !== "GET") headers["X-CSRF-Token"] = csrf;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch("./api" + path, {
        method,
        headers,
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, "Could not reach SunHive Admin.");
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || data === null) {
      const message = typeof data?.error === "string" ? data.error : "The request could not be completed.";
      throw new ApiError(response.status, message);
    }
    return data as T;
  };
}

export function value(form: FormData, key: string) {
  const entry = form.get(key);
  return typeof entry === "string" ? entry : "";
}

export type Execute = (operation: () => Promise<void>, notice?: string) => Promise<void>;

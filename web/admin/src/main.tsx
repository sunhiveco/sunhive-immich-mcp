import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, createApi, value } from "./api";
import type { Accounts, Activity, Execute, Session } from "./api";
import { Connections } from "./Connections";
import { Users } from "./Users";
import { Brand, Feedback, Panel } from "./ui";
import "./styles.css";

const pages = {
  connections: { name: "Connections", detail: "Verify Immich accounts and manage their API keys." },
  users: { name: "MCP users", detail: "Link existing OAuth identities to an Immich account and choose their capabilities." },
  activity: { name: "Activity", detail: "Review access and connection changes." },
} as const;

type Page = keyof typeof pages;

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "The request could not be completed.";
}

function ActivityTable({ events }: { events: Activity[] }) {
  return (
    <Panel title="Recent changes">
      {events.length === 0 ? <p className="muted">No account changes recorded yet.</p> : (
        <div className="audit-wrap" tabIndex={0} role="region" aria-label="Account changes">
          <table>
            <thead><tr><th scope="col">Time</th><th scope="col">Action</th><th scope="col">Target</th></tr></thead>
            <tbody>
              {events.map((event, index) => {
                const date = new Date(event.at);
                return (
                  <tr key={`${event.at}-${event.action}-${event.target}-${index}`}>
                    <td><time dateTime={event.at}>{Number.isFinite(date.getTime()) ? date.toLocaleString() : event.at}</time></td>
                    <td>{event.action}</td><td>{event.target}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function App() {
  const [session, setSession] = useState<Session>();
  const [accounts, setAccounts] = useState<Accounts>();
  const [page, setPage] = useState<Page>("connections");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const busy = useRef(false);
  const api = useMemo(() => createApi(session?.csrf), [session?.csrf]);

  useEffect(() => {
    let active = true;
    void createApi()<Session>("/session").then((result) => {
      if (active) setSession(result);
    }).catch((failure: unknown) => {
      if (active) {
        setError(message(failure));
        setSession({ authenticated: false });
      }
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!session?.authenticated) return;
    let active = true;
    setAccounts(undefined);
    void api<Accounts>("/accounts").then((result) => {
      if (active) setAccounts(result);
    }).catch((failure: unknown) => {
      if (active) {
        setError(message(failure));
        if (failure instanceof ApiError && failure.status === 401) setSession({ authenticated: false });
      }
    });
    return () => { active = false; };
  }, [api, session?.authenticated]);

  async function refresh() {
    setAccounts(await api<Accounts>("/accounts"));
  }

  const execute: Execute = async (operation, done = "") => {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError("");
    setNotice("");
    try {
      await operation();
      setNotice(done);
    } catch (failure: unknown) {
      if (failure instanceof ApiError && failure.status === 401 && session?.authenticated) {
        setAccounts(undefined);
        setSession({ authenticated: false });
        setError("Your operator session ended. Sign in again.");
      } else {
        setError(message(failure));
      }
    } finally {
      setPending(false);
      busy.current = false;
    }
  };

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const password = value(new FormData(form), "password");
    form.reset();
    void execute(async () => {
      const result = await api<Session>("/session", "POST", { password });
      if (!result.authenticated || !result.csrf) {
        throw new ApiError(401, "Sign-in was not accepted.");
      }
      setSession(result);
    });
  }

  function signOut() {
    void execute(async () => {
      await api<Session>("/session", "DELETE");
      setSession({ authenticated: false });
      setAccounts(undefined);
      setPage("connections");
    });
  }

  if (!session?.authenticated) {
    return (
      <main className="login-shell">
        <section className="panel">
          <Brand />
          <h1>Operator sign-in</h1>
          <p className="muted">Manage SunHive’s Immich connections and MCP access.</p>
          <form onSubmit={signIn}>
            <label>Operator password
              <input name="password" type="password" required autoComplete="current-password" maxLength={256} disabled={!session || pending} />
            </label>
            <Feedback error={error} notice="" />
            <button className="primary" disabled={!session || pending}>{pending ? "Signing in…" : "Sign in"}</button>
          </form>
        </section>
      </main>
    );
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav aria-label="Administration">
          {(Object.keys(pages) as Page[]).map((key) => (
            <button type="button" className="nav-button" key={key} aria-current={page === key ? "page" : undefined}
              onClick={() => { setPage(key); setNotice(""); setError(""); }}
            >{pages[key].name}</button>
          ))}
        </nav>
        <button type="button" className="secondary logout" disabled={pending} onClick={signOut}>Sign out</button>
      </aside>
      <main className="main" aria-busy={pending}>
        <header className="heading">
          <h1>{pages[page].name}</h1>
          <p className="muted">{pages[page].detail}</p>
        </header>
        <Feedback error={error} notice={notice} />
        {!accounts ? (
          error ? <button className="secondary" disabled={pending} onClick={() => void execute(refresh)}>Retry</button>
            : <p className="muted" role="status">Loading accounts…</p>
        ) : page === "connections" ? (
          <Connections connections={accounts.connections} api={api} pending={pending} execute={execute} refresh={refresh} />
        ) : page === "users" ? (
          <Users accounts={accounts} api={api} pending={pending} execute={execute} refresh={refresh} />
        ) : (
          <ActivityTable events={accounts.activity} />
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);

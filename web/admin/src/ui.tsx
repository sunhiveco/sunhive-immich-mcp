import type { ReactNode } from "react";

export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark" aria-hidden="true">S</span>
      <span>SunHive <span className="muted">Admin</span></span>
    </div>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function Status({ enabled }: { enabled: boolean }) {
  return <span className={enabled ? "status enabled" : "status"}>{enabled ? "Enabled" : "Disabled"}</span>;
}

export function Feedback({ error, notice }: { error: string; notice: string }) {
  return (
    <>
      {error && <p className="feedback error" role="alert">{error}</p>}
      {notice && <p className="feedback" role="status">{notice}</p>}
    </>
  );
}

export function KeyInput({ label = "Immich API key" }: { label?: string }) {
  return (
    <label>
      {label}
      <input type="password" name="key" autoComplete="off" spellCheck={false} required maxLength={4096} />
    </label>
  );
}

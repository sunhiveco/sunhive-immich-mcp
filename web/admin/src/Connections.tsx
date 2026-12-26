import { useState } from "react";
import type { FormEvent } from "react";
import { value } from "./api";
import type { Api, Connection, Execute, VerifiedAccount } from "./api";
import { KeyInput, Panel, Status } from "./ui";

interface Props {
  connections: Connection[];
  pending: boolean;
  api: Api;
  execute: Execute;
  refresh: () => Promise<void>;
}

export function Connections({ connections, pending, api, execute, refresh }: Props) {
  const [verified, setVerified] = useState<VerifiedAccount>();
  const [rotateId, setRotateId] = useState("");
  const [disableId, setDisableId] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const host = value(data, "host").trim();
    const key = value(data, "key");
    const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
    if (action === "save" && verified) {
      void execute(async () => {
        await api<Connection>("/connections", "POST", {
          host,
          key,
          label: value(data, "label").trim(),
          expected_owner: verified.owner,
        });
        form.reset();
        setVerified(undefined);
        await refresh();
      }, "Connection saved. Restart the MCP listener to load new connections.");
    } else {
      setVerified(undefined);
      void execute(async () => {
        const result = await api<VerifiedAccount>("/connections/test", "POST", { host, key });
        const current = new FormData(form);
        if (value(current, "host").trim() === host && value(current, "key") === key) setVerified(result);
      });
    }
  }

  function rotate(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const form = event.currentTarget;
    const key = value(new FormData(form), "key");
    void execute(async () => {
      await api<Connection>(`/connections/${encodeURIComponent(id)}/rotate`, "POST", { key });
      form.reset();
      setRotateId("");
      await refresh();
    }, "Key rotated. Restart the MCP listener to load the new key.");
  }

  return (
    <div className="panel-grid">
      <Panel title="Immich connections">
        {connections.length === 0 && <p className="muted">No Immich connections yet.</p>}
        <ul className="entry-list">
          {connections.map((row) => (
            <li className="entry" key={row.id}>
              <div className="entry-header">
                <h3 className="entry-title">{row.label}</h3>
                <Status enabled={row.enabled} />
              </div>
              <p className="entry-detail">{row.host} · Immich {row.version}</p>
              <p className="entry-detail">Owner {row.owner}</p>
              <details>
                <summary>API key permissions</summary>
                <p className="entry-detail">{row.permissions.join(", ") || "None reported"}</p>
              </details>
              {row.enabled && rotateId !== row.id && disableId !== row.id && (
                <div className="actions">
                  <button className="secondary" type="button" disabled={pending} onClick={() => { setRotateId(row.id); setDisableId(""); }}>Rotate key</button>
                  <button className="secondary danger" type="button" disabled={pending} onClick={() => { setDisableId(row.id); setRotateId(""); }}>Disable</button>
                </div>
              )}
              {rotateId === row.id && (
                <form onSubmit={(event) => rotate(event, row.id)}>
                  <KeyInput label="Replacement API key" />
                  <div className="actions">
                    <button className="primary" disabled={pending}>Save replacement</button>
                    <button className="secondary" type="button" disabled={pending} onClick={() => setRotateId("")}>Cancel</button>
                  </div>
                </form>
              )}
              {disableId === row.id && (
                <div className="fields">
                  <p>Disable this connection and revoke access for its linked users?</p>
                  <div className="actions">
                    <button className="secondary danger" disabled={pending} onClick={() => void execute(async () => {
                      await api(`/connections/${encodeURIComponent(row.id)}/disable`, "POST", {});
                      setDisableId("");
                      await refresh();
                    }, "Connection disabled.")}>Disable connection</button>
                    <button className="secondary" disabled={pending} onClick={() => setDisableId("")}>Cancel</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Add connection">
        <form onSubmit={submit} onChange={(event) => {
          if (event.target instanceof HTMLInputElement && ["host", "key"].includes(event.target.name)) setVerified(undefined);
        }}>
          <label>Label<input name="label" required maxLength={80} placeholder="Family photos" /></label>
          <label>Immich hostname<input name="host" required maxLength={253} placeholder="photos.example.com" /></label>
          <KeyInput />
          {verified && (
            <div className="connection-check" role="status">
              <p><strong>Verified owner</strong></p>
              <p>{verified.owner}</p>
              <p>Immich {verified.version}</p>
              <p>{verified.permissions.join(", ") || "No permissions reported"}</p>
            </div>
          )}
          <div className="actions">
            <button className={verified ? "secondary" : "primary"} value="test" disabled={pending}>Test connection</button>
            {verified && <button className="primary" value="save" disabled={pending}>Confirm owner and save</button>}
          </div>
        </form>
      </Panel>
    </div>
  );
}

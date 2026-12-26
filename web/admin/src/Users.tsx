import { useState } from "react";
import type { FormEvent } from "react";
import { value } from "./api";
import type { Accounts, Api, Execute, Link } from "./api";
import { Panel, Status } from "./ui";

const capabilities = [
  ["edit", "Native editing and linked saves"],
  ["albums", "Private album management"],
  ["assets", "Asset management"],
  ["metadata", "Metadata updates"],
] as const;

export function Users({ accounts, api, pending, execute, refresh }: {
  accounts: Accounts;
  api: Api;
  pending: boolean;
  execute: Execute;
  refresh: () => Promise<void>;
}) {
  const [disableId, setDisableId] = useState("");
  const [disableUser, setDisableUser] = useState("");
  const enabled = accounts.connections.filter((row) => row.enabled);

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    void execute(async () => {
      await api<Link>("/links", "POST", {
        subject: value(data, "subject").trim(),
        client_id: value(data, "client_id").trim(),
        connection_id: value(data, "connection_id"),
        capabilities: data.getAll("capabilities"),
      });
      form.reset();
      await refresh();
    }, "User linked. Restart the MCP listener to load new links.");
  }

  function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const username = value(data, "username");
    const password = value(data, "password");
    form.reset();
    void execute(async () => {
      await api("/users", "POST", { username, password });
      await refresh();
    }, "Local user created.");
  }

  return (
    <div className="panel-grid">
      {accounts.users && <Panel title="Local sign-in">
        <ul className="entry-list">
          {accounts.users.map((user) => (
            <li key={user.subject} className="entry">
              <div className="entry-header">
                <h3 className="entry-title">{user.username}</h3>
                <Status enabled={user.enabled} />
              </div>
              {user.enabled && disableUser !== user.subject && (
                <div><button className="secondary danger" disabled={pending}
                  onClick={() => setDisableUser(user.subject)}>Disable sign-in</button></div>
              )}
              {user.enabled && disableUser === user.subject && <div className="actions">
                <button className="secondary danger" disabled={pending} onClick={() => void execute(async () => {
                  await api(`/users/${encodeURIComponent(user.subject)}/disable`, "POST", {});
                  setDisableUser("");
                  await refresh();
                }, "Sign-in disabled and active authorizations revoked.")}>Confirm disable</button>
                <button className="secondary" disabled={pending} onClick={() => setDisableUser("")}>Cancel</button>
              </div>}
            </li>
          ))}
        </ul>
        <form onSubmit={createUser}>
          <label>Username<input name="username" required minLength={3} maxLength={64}
            autoComplete="off" /></label>
          <label>Initial password<input name="password" type="password" required minLength={16}
            maxLength={256} autoComplete="new-password" /></label>
          <div><button className="primary" disabled={pending}>Create user</button></div>
        </form>
      </Panel>}
      <Panel title="MCP users">
        {accounts.links.length === 0 && <p className="muted">No OAuth identities are linked yet.</p>}
        <ul className="entry-list">
          {accounts.links.map((link) => {
            const connection = accounts.connections.find((row) => row.id === link.connection_id);
            return (
              <li className="entry" key={link.id}>
                <div className="entry-header">
                  <h3 className="entry-title">{accounts.users?.find((user) => user.subject === link.subject)?.username ?? link.subject}</h3>
                  <Status enabled={link.enabled && Boolean(connection?.enabled)} />
                </div>
                <p className="entry-detail">Client {link.client_id}</p>
                <p className="entry-detail">{connection?.label ?? "Unresolved connection"} · {link.capabilities.join(", ") || "Read only"}</p>
                {link.enabled && disableId === link.id && (
                  <div className="fields">
                    <p>Revoke this identity’s access and pending approvals?</p>
                    <div className="actions">
                      <button className="secondary danger" disabled={pending} onClick={() => void execute(async () => {
                        await api(`/links/${encodeURIComponent(link.id)}/disable`, "POST", {});
                        setDisableId("");
                        await refresh();
                      }, "User link disabled.")}>Disable user link</button>
                      <button className="secondary" disabled={pending} onClick={() => setDisableId("")}>Cancel</button>
                    </div>
                  </div>
                )}
                {link.enabled && disableId !== link.id && <div><button className="secondary danger" disabled={pending} onClick={() => setDisableId(link.id)}>Disable</button></div>}
              </li>
            );
          })}
        </ul>
      </Panel>
      <Panel title="Link existing OAuth identity">
        {enabled.length === 0 ? <p className="muted">Add an enabled Immich connection before linking a user.</p> : (
          <form onSubmit={add}>
            {accounts.users ? <label>Local user
              <select name="subject" defaultValue="" required>
                <option value="" disabled>Select a user</option>
                {accounts.users.filter((user) => user.enabled).map((user) => (
                  <option key={user.subject} value={user.subject}>{user.username}</option>
                ))}
              </select>
            </label> : <label>OAuth subject<input name="subject" required maxLength={512} /></label>}
            <label>OAuth client ID<input name="client_id" required maxLength={512} /></label>
            <label>Immich account
              <select name="connection_id" defaultValue="" required>
                <option value="" disabled>Select a connection</option>
                {enabled.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}
              </select>
            </label>
            <fieldset>
              <legend>Optional write and edit capabilities</legend>
              {capabilities.map(([key, label]) => (
                <label className="checkbox" key={key}>
                  <input type="checkbox" name="capabilities" value={key} />
                  {label}
                </label>
              ))}
            </fieldset>
            <div><button className="primary" disabled={pending}>Link user</button></div>
          </form>
        )}
      </Panel>
    </div>
  );
}

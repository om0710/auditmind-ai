"use client";

import { useCallback, useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { ErrorNote, Loading, roleLabel } from "@/components/states";
import { api } from "@/services/api";
import type { Page, User } from "@/types/api";

export default function UsersPage() {
  const { me } = useSession();
  const [users, setUsers] = useState<User[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [roles, setRoles] = useState<string[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async (cursor?: string) => {
    const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
    const page = await api<Page<User>>(`/api/users${query}`);
    setUsers((current) => (cursor && current ? [...current, ...page.items] : page.items));
    setNext(page.next_cursor ?? null);
  }, []);

  const run = useCallback(async (action: () => Promise<unknown>) => {
    setError("");
    try {
      await action();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    }
  }, []);

  useEffect(() => {
    run(async () => {
      setRoles(await api<string[]>("/api/roles"));
      await load();
    });
  }, [load, run]);

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const body = {
      email: data.get("email"),
      full_name: data.get("full_name"),
      password: data.get("password"),
      roles: [data.get("role")],
    };
    if (await run(() => api("/api/users", { method: "POST", body }))) {
      form.reset();
      await run(() => load());
    }
  }

  const update = (user: User, body: object) =>
    run(async () => {
      await api(`/api/users/${user.id}`, { method: "PATCH", body });
      await load();
    });

  return (
    <div className="max-w-4xl space-y-6">
      <h1 className="text-xl font-semibold">Users</h1>
      <ErrorNote message={error} />
      <form onSubmit={create} className="card grid gap-3 sm:grid-cols-2">
        <h2 className="font-medium sm:col-span-2">Add a user</h2>
        <label><span className="label">Name</span><input className="input" name="full_name" required /></label>
        <label><span className="label">Email</span><input className="input" name="email" type="email" required /></label>
        <label>
          <span className="label">Temporary password</span>
          <input className="input" name="password" type="password" minLength={12} required autoComplete="new-password" />
        </label>
        <label>
          <span className="label">Role</span>
          <select className="input" name="role" required>
            {roles.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
          </select>
        </label>
        <div className="sm:col-span-2"><button className="button">Add user</button></div>
      </form>

      {!users ? (!error && <Loading />) : (
        <div className="card overflow-x-auto p-0">
          <table className="w-full">
            <thead>
              <tr><th className="th">Name</th><th className="th">Role</th><th className="th">Status</th><th className="th">Action</th></tr>
            </thead>
            <tbody>
              {users.map((user) => {
                const self = user.id === me?.id;
                return (
                  <tr key={user.id}>
                    <td className="td">
                      {user.full_name}
                      <span className="block text-xs text-neutral-600 dark:text-neutral-400">{user.email}</span>
                    </td>
                    <td className="td">
                      {self ? user.roles.map(roleLabel).join(", ") : (
                        <select className="input" aria-label={`Role for ${user.email}`} value={user.roles[0]}
                          onChange={(e) => update(user, { roles: [e.target.value] })}>
                          {roles.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
                        </select>
                      )}
                    </td>
                    <td className="td">{user.is_active ? "Active" : "Deactivated"}</td>
                    <td className="td">
                      {self ? <span className="text-neutral-600 dark:text-neutral-400">You</span> : (
                        <button className="button-quiet" onClick={() => update(user, { is_active: !user.is_active })}>
                          {user.is_active ? "Deactivate" : "Reactivate"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {next && <button className="button-quiet" onClick={() => run(() => load(next))}>Load more</button>}
    </div>
  );
}

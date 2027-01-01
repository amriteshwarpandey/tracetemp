"use client";

import { useSession } from "@/components/session";
import { Problem } from "@/components/shell";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { UserOut } from "@/lib/types";

const ROLES = {
  pending: "Waiting, sees nothing",
  viewer: "Viewer, can look",
  operator: "Operator, runs shipments",
  admin: "Administrator, also manages devices and people",
};

export default function PeoplePage() {
  const { user } = useSession();
  const people = useApi<UserOut[]>("/users");
  const { busy, error, run } = useAction();
  return (
    <section className="max-w-3xl">
      <h1>People</h1>
      <p className="mt-1 text-soft">New accounts see nothing until you choose a role.</p>
      <Problem message={people.error ?? error} />
      <ul className="sheet mt-4 divide-y divide-grid">
        {people.data?.map((person) => (
          <li key={person.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
            <span>
              <strong>{person.name}</strong> <span className="text-soft">{person.email}</span>
            </span>
            <select
              aria-label={`Role of ${person.name}`}
              className="border border-[#86a3b3] bg-white px-2 py-1"
              disabled={busy || person.id === user?.id}
              value={person.role}
              onChange={(event) =>
                run(async () => {
                  await api(`/users/${person.id}/role`, { method: "PUT", json: { role: event.target.value } });
                  await people.reload();
                })
              }
            >
              {Object.entries(ROLES).map(([role, label]) => (
                <option key={role} value={role}>
                  {label}
                </option>
              ))}
            </select>
          </li>
        ))}
      </ul>
    </section>
  );
}

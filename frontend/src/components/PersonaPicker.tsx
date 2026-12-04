"use client";

import { useEffect, useState } from "react";
import { getPersonas } from "@/lib/api";

type Persona = { customer_id: string; name: string; email: string; tier: string; card_last4: string };

// Demo accounts to copy into the chat when verifying.
export function PersonaPicker() {
  const [people, setPeople] = useState<Persona[] | null>(null);
  useEffect(() => {
    getPersonas().then(setPeople).catch(() => setPeople([]));
  }, []);

  if (people === null) return <p className="text-sm text-muted">Loading demo accounts…</p>;
  if (people.length === 0) return <p className="text-sm text-muted">Demo accounts are offline right now.</p>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-muted">
          <tr>
            <th className="py-1 pr-4">Name</th>
            <th className="py-1 pr-4">Email</th>
            <th className="py-1 pr-4">Plan</th>
            <th className="py-1">Card last 4</th>
          </tr>
        </thead>
        <tbody>
          {people.map((p) => (
            <tr key={p.customer_id} className="border-t border-line">
              <td className="py-1 pr-4">{p.name}</td>
              <td className="py-1 pr-4 readout text-xs">{p.email}</td>
              <td className="py-1 pr-4">{p.tier}</td>
              <td className="py-1 readout">{p.card_last4}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

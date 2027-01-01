"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Alert } from "@/lib/model";
import { Problem, useCanOperate } from "./shell";

export function AlertList({ alerts, reload, links }: { alerts: Alert[]; reload: () => Promise<void>; links?: boolean }) {
  const { busy, error, run } = useAction();
  const operator = useCanOperate();
  return (
    <>
      <Problem message={error} />
      <ul className="sheet divide-y divide-grid">
        {alerts.map((alert) => {
          const serious = alert.severity === "critical" && !alert.resolved_at;
          return (
            <li key={alert.id} className={`flex flex-wrap items-center gap-x-5 gap-y-2 border-l-[6px] px-4 py-3 ${serious ? "border-l-out" : "border-l-edge"}`}>
              <div className="min-w-64 grow basis-80">
                <p className={alert.resolved_at ? "" : "font-semibold"}>{alert.message}</p>
                <p className="text-soft">
                  {alert.severity === "critical" ? "Critical" : "Warning"}, raised {ago(alert.created_at)}
                  {alert.resolved_at
                    ? `, over ${ago(alert.resolved_at)}`
                    : alert.acknowledged_at
                      ? `, someone took it on ${ago(alert.acknowledged_at)}`
                      : ""}
                </p>
              </div>
              {links && alert.shipment_id && (
                <Link className="link" href={`/shipments/${alert.shipment_id}`}>
                  Open shipment
                </Link>
              )}
              {operator && !alert.acknowledged_at && !alert.resolved_at && (
                <button
                  className="button quiet"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api(`/alerts/${alert.id}/acknowledge`, { method: "POST" });
                      await reload();
                    })
                  }
                >
                  I am on it
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

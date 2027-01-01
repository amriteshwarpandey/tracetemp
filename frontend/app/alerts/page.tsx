"use client";

import { useState } from "react";
import { AlertList } from "@/components/alert-list";
import { Problem } from "@/components/shell";
import { plural } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import type { Alert } from "@/lib/model";

export default function AlertsPage() {
  const [past, setPast] = useState(false);
  const { data, error, reload } = useApi<Alert[]>(`/alerts?open_only=${!past}`);
  useLive("/ws", (message) => {
    if (message.type === "alert") void reload();
  });
  const open = data?.filter((alert) => !alert.resolved_at).length;
  return (
    <div className="grid gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>{open === undefined ? "Alerts" : open ? `${plural(open, "open alert")}` : "Nothing needs you now"}</h1>
          <p className="mt-1 text-soft">An alert closes by itself when its cause is gone.</p>
        </div>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={past} onChange={(event) => setPast(event.target.checked)} />
          Show closed alerts
        </label>
      </header>
      <Problem message={error} />
      {data && data.length > 0 && <AlertList alerts={data} reload={reload} links />}
    </div>
  );
}

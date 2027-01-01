"use client";

import { useParams } from "next/navigation";
import { useMemo, useRef, useState } from "react";
import { AlertList } from "@/components/alert-list";
import { Problem, useCanOperate } from "@/components/shell";
import { StripChart } from "@/components/strip-chart";
import { api } from "@/lib/api";
import { ago, dateTime, plural } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { degrees, extend, pointOf, type Alert, type Point, type Reading, type Report, type Series } from "@/lib/model";
import type { ShipmentOut } from "@/lib/types";

export default function ShipmentPage() {
  const { id } = useParams<{ id: string }>();
  const shipment = useApi<ShipmentOut>(`/shipments/${id}`);
  const series = useApi<Series>(`/shipments/${id}/series?points=500`);
  const report = useApi<Report>(`/shipments/${id}/report`);
  const alerts = useApi<Alert[]>(`/alerts?open_only=false&shipment_id=${id}`);
  const [live, setLive] = useState<Point[]>([]);
  const checked = useRef(0);
  useLive("/ws", (message) => {
    const reading = message as unknown as Reading;
    if (message.type === "reading" && reading.shipment_id === id) {
      setLive((old) => [...old, pointOf(reading)].slice(-1000));
      if (Date.now() - checked.current > 15_000) {
        checked.current = Date.now();
        void report.reload();
      }
    }
    if (message.type === "alert") {
      void alerts.reload();
      void report.reload();
    }
  });
  const points = useMemo(() => extend(series.data?.points ?? [], live), [series.data, live]);
  if (!shipment.data) return <Problem message={shipment.error} />;
  const s = shipment.data;
  const latest = live.at(-1)?.avg ?? points.at(-1)?.avg;
  const out = latest != null && (latest < s.product.min_c || latest > s.product.max_c);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-9">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <h1>
            {s.reference}, {s.origin} to {s.destination}
          </h1>
          <p className="mt-1.5 text-soft">
            {s.product.name} with {s.device.label || s.device.serial}. Left {dateTime(s.started_at)}
            {s.ended_at ? `, arrived ${dateTime(s.ended_at)}.` : "."}
          </p>
        </div>
        {!s.ended_at && (
          <p className="text-right">
            <span className={`dial block text-6xl leading-none ${out ? "text-out" : ""}`}>{degrees(latest)}</span>
            <span className="text-soft">{points.length > 0 && ago(points.at(-1)!.ts)}</span>
          </p>
        )}
      </header>
      <Problem message={series.error ?? report.error ?? alerts.error} />

      <section className="sheet p-4">
        <h2 className="mb-3">Temperature</h2>
        <StripChart points={points} low={s.product.min_c} high={s.product.max_c} height={340} label={`Temperature of ${s.reference}`} />
        <h2 className="mb-3 mt-6">Humidity</h2>
        <StripChart points={points} value="humidity" high={s.product.max_humidity} height={150} label={`Humidity around ${s.reference}`} />
      </section>

      {report.data && <Record report={report.data} shipment={s} reload={shipment.reload} />}

      {alerts.data && alerts.data.length > 0 && (
        <section>
          <h2 className="mb-3">Alerts on this trip</h2>
          <AlertList alerts={alerts.data} reload={alerts.reload} />
        </section>
      )}
    </div>
  );
}

function Record({ report, shipment, reload }: { report: Report; shipment: ShipmentOut; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const operator = useCanOperate();
  const [sure, setSure] = useState(false);
  const review = report.verdict === "needs_review";
  const figures: [string, string][] = [
    ["Coldest", degrees(report.min_c)],
    ["Warmest", degrees(report.max_c)],
    ["Mean kinetic temperature", degrees(report.mean_kinetic_c)],
    ["Time outside", `${Math.round(report.minutes_outside)} of ${report.limits.allowed_excursion_minutes} min allowed`],
    ["Readings", report.readings.toLocaleString("en")],
  ];
  return (
    <section className={`sheet border-t-[6px] p-5 ${review ? "border-t-out" : "border-t-good"}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2>{review ? "A person must review this trip" : "The trip stayed within its limits"}</h2>
          <ul className="mt-1">
            {report.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
        <div className="flex flex-wrap gap-2">
          <a className="button quiet" href={`/api/v1/shipments/${shipment.id}/readings.csv`}>
            Download readings
          </a>
          {operator &&
            !shipment.ended_at &&
            (sure ? (
              <button
                className="button"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api(`/shipments/${shipment.id}/finish`, { method: "POST" });
                    await reload();
                  })
                }
              >
                Yes, it has arrived
              </button>
            ) : (
              <button className="button" onClick={() => setSure(true)}>
                Finish the trip
              </button>
            ))}
        </div>
      </div>
      <Problem message={error} />
      <dl className="mt-5 flex flex-wrap gap-x-10 gap-y-4">
        {figures.map(([name, value]) => (
          <div key={name}>
            <dt className="text-soft">{name}</dt>
            <dd className="dial text-2xl">{value}</dd>
          </div>
        ))}
      </dl>
      {report.excursions.length > 0 && (
        <div className="mt-5 overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left">
            <thead className="text-soft">
              <tr>
                <th className="py-1 font-normal">Outside the limits</th>
                <th className="py-1 font-normal">From</th>
                <th className="py-1 font-normal">Until</th>
                <th className="py-1 text-right font-normal">Furthest</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {report.excursions.map((e) => (
                <tr key={e.id} className="border-t border-grid">
                  <td className="py-1.5">
                    {e.direction === "high" ? "Too warm" : "Too cold"}
                    {e.severity === "critical" && ", critical"}
                  </td>
                  <td>{dateTime(e.started_at)}</td>
                  <td>{e.ended_at ? dateTime(e.ended_at) : "Still outside"}</td>
                  <td className="text-right">{degrees(e.peak_c)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report.gaps.length > 0 && (
        <p className="mt-4">
          {plural(report.gaps.length, "gap")} without readings:{" "}
          {report.gaps.map((g) => `${g.minutes} min from ${dateTime(g.from)}`).join("; ")}.
        </p>
      )}
      <p className="mt-4 max-w-[75ch] text-soft">
        Limits: {degrees(report.limits.min_c, 0)} to {degrees(report.limits.max_c, 0)}. Source: {report.limits.source}. This
        record states what was measured. It does not release the goods.
      </p>
    </section>
  );
}

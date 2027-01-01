"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Condition } from "@/components/condition";
import { Problem, useCanOperate } from "@/components/shell";
import { StripChart } from "@/components/strip-chart";
import { ago, dateTime, plural } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { degrees, extend, pointOf, worstFirst, type Point, type Reading, type Series } from "@/lib/model";
import type { ShipmentRow } from "@/lib/types";

const NONE: Point[] = [];

export default function FleetPage() {
  const { data, error, reload } = useApi<ShipmentRow[]>("/shipments");
  const [live, setLive] = useState<Record<string, Point[]>>({});
  const operator = useCanOperate();
  const connected = useLive("/ws", (message) => {
    if (message.type === "alert") void reload();
    const reading = message as unknown as Reading;
    const id = message.type === "reading" && reading.shipment_id;
    if (id) setLive((old) => ({ ...old, [id]: [...(old[id] ?? []), pointOf(reading)].slice(-500) }));
  });

  const running = useMemo(() => data?.filter((s) => !s.ended_at).sort(worstFirst), [data]);
  const done = data?.filter((s) => s.ended_at);
  const outside = running?.filter((s) => s.condition === "critical").length ?? 0;

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>
            {!running
              ? "Loading shipments…"
              : outside
                ? `${plural(outside, "shipment is", "shipments are")} outside the limits`
                : running.length
                  ? "Every shipment with a signal is within its limits"
                  : "No shipment is on the road"}
          </h1>
          <p className="mt-1 text-soft">
            {running && `${running.length} on the road. `}
            {connected ? "New readings appear as they arrive." : "Not connected for live readings. Trying again…"}
          </p>
        </div>
        {operator && (
          <Link className="button" href="/shipments/new">
            Start a shipment
          </Link>
        )}
      </header>
      <Problem message={error} />
      <ul className="grid gap-4">
        {running?.map((shipment) => (
          <Strip key={shipment.id} shipment={shipment} live={live[shipment.id] ?? NONE} />
        ))}
      </ul>
      {done && done.length > 0 && (
        <section>
          <h2>Arrived</h2>
          <ul className="sheet mt-3 divide-y divide-grid">
            {done.map((shipment) => (
              <li key={shipment.id} className="flex flex-wrap gap-x-6 gap-y-1 px-4 py-2.5">
                <Link className="link min-w-24 font-semibold" href={`/shipments/${shipment.id}`}>
                  {shipment.reference}
                </Link>
                <span className="grow">
                  {shipment.origin} to {shipment.destination}
                </span>
                <span className={shipment.excursions ? "font-semibold text-out" : "text-soft"}>
                  {shipment.excursions ? `${shipment.excursions} times outside the limits` : "Never outside the limits"}
                </span>
                <span className="text-soft">{dateTime(shipment.ended_at!)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Strip({ shipment, live }: { shipment: ShipmentRow; live: Point[] }) {
  const { data } = useApi<Series>(`/shipments/${shipment.id}/series?points=160`);
  const points = useMemo(() => extend(data?.points ?? NONE, live), [data, live]);
  const { min_c, max_c, name } = shipment.product;
  const latest = live.at(-1)?.avg ?? shipment.device.last_temperature;
  const seen = live.at(-1)?.ts ?? shipment.device.last_seen_at;
  const silent = shipment.condition === "unknown" && !live.length;
  const out = latest != null && (latest < min_c || latest > max_c);
  const condition = live.length ? (out ? "critical" : shipment.condition === "warning" ? "warning" : "normal") : shipment.condition;

  return (
    <li>
      <Link href={`/shipments/${shipment.id}`} className="sheet grid items-stretch hover:border-case md:grid-cols-[15rem_1fr_10.5rem]">
        <div className="px-4 py-3">
          <p className="text-lg font-semibold leading-snug">{shipment.reference}</p>
          <p className="leading-snug">
            {shipment.origin} to {shipment.destination}
          </p>
          <p className="text-[0.95rem] text-soft">{name}</p>
          <p className="mt-1.5 text-[0.95rem]">
            <Condition value={condition} />
          </p>
        </div>
        <div className="border-grid max-md:border-y md:border-x">
          <StripChart compact height={128} points={points} low={min_c} high={max_c} label={`Temperature of ${shipment.reference} since it left`} />
        </div>
        <div className="flex flex-col justify-center px-4 py-3 md:text-right">
          <p className={`dial text-4xl leading-none ${silent ? "text-soft" : out ? "text-out" : ""}`}>{degrees(latest)}</p>
          <p className="mt-1.5 text-[0.95rem] leading-snug text-soft">
            {seen ? ago(seen) : "No reading yet"}
            <br />
            Keep {degrees(min_c, 0).replace(" °C", "")} to {degrees(max_c, 0)}
          </p>
        </div>
      </Link>
    </li>
  );
}

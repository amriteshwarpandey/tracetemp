"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { Problem } from "@/components/shell";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { degrees } from "@/lib/model";
import type { DeviceKey, DeviceOut, ProductOut } from "@/lib/types";

export default function DevicesPage() {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-12">
      <Devices />
      <Products />
    </div>
  );
}

function Devices() {
  const devices = useApi<DeviceOut[]>("/devices");
  const admin = useSession().user?.role === "admin";
  const [form, setForm] = useState({ serial: "", label: "" });
  const [fresh, setFresh] = useState<DeviceKey>();
  const { busy, error, run } = useAction();
  const act = (path: string) =>
    run(async () => {
      const result = await api<DeviceOut | DeviceKey>(path, { method: "POST" });
      setFresh("key" in result ? result : undefined);
      await devices.reload();
    });
  return (
    <section>
      <h1>Devices</h1>
      <Problem message={devices.error ?? error} />
      {fresh && (
        <div role="status" className="mt-4 bg-band p-4">
          <p>
            Key for <strong>{fresh.serial}</strong>. Put it in the device’s <code>config.h</code> now, because it is not shown
            again. An older key stops working.
          </p>
          <code className="mt-2 block select-all break-all">{fresh.key}</code>
        </div>
      )}
      <ul className="sheet mt-4 divide-y divide-grid">
        {devices.data?.map((device) => (
          <li key={device.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2.5">
            <span className="min-w-56 grow">
              <strong>{device.label || device.serial}</strong> <span className="text-soft">{device.serial}</span>
            </span>
            <span className="text-soft">
              {device.is_active
                ? device.last_seen_at
                  ? `${degrees(device.last_temperature)}, ${ago(device.last_seen_at)}`
                  : "Never seen"
                : "Switched off"}
            </span>
            <span className={device.battery != null && device.battery < 20 ? "font-semibold text-out" : "text-soft"}>
              {device.battery != null && `Battery ${Math.round(device.battery)}%`}
            </span>
            {admin && (
              <span className="flex gap-4">
                <button className="link" disabled={busy} onClick={() => void act(`/devices/${device.id}/rotate-key`)}>
                  New key
                </button>
                <button
                  className="link"
                  disabled={busy}
                  onClick={() => void act(`/devices/${device.id}/${device.is_active ? "deactivate" : "activate"}`)}
                >
                  {device.is_active ? "Switch off" : "Switch on"}
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {admin && (
        <form
          className="sheet mt-4 grid items-end gap-4 p-4 sm:grid-cols-[1fr_1.5fr_auto]"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              setFresh(await api<DeviceKey>("/devices", { json: form }));
              setForm({ serial: "", label: "" });
              await devices.reload();
            });
          }}
        >
          <label className="field">
            Serial number
            <input required placeholder="TT-006" value={form.serial} onChange={(e) => setForm({ ...form, serial: e.target.value })} />
          </label>
          <label className="field">
            Where it is fitted
            <input placeholder="Truck MH-12-4471" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
          </label>
          <button className="button" disabled={busy}>
            Add device
          </button>
        </form>
      )}
    </section>
  );
}

function Products() {
  const products = useApi<ProductOut[]>("/products");
  const admin = useSession().user?.role === "admin";
  const empty = { name: "", min_c: "", max_c: "", allowed_excursion_minutes: "30", source: "" };
  const [form, setForm] = useState(empty);
  const { busy, error, run } = useAction();
  const field = (name: keyof typeof form) => ({
    required: true,
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: event.target.value }),
  });
  return (
    <section>
      <h2>Products and their limits</h2>
      <Problem message={products.error} />
      <ul className="sheet mt-4 divide-y divide-grid">
        {products.data?.map((p) => (
          <li key={p.id} className="flex flex-wrap gap-x-6 px-4 py-2.5">
            <strong className="min-w-48">{p.name}</strong>
            <span className="grow">
              {degrees(p.min_c, 0)} to {degrees(p.max_c, 0)}, at most {p.allowed_excursion_minutes} minutes outside
            </span>
            <span className="text-soft">{p.source}</span>
          </li>
        ))}
      </ul>
      {admin && (
        <form
          className="sheet mt-4 grid gap-4 p-4"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const { min_c, max_c, allowed_excursion_minutes: minutes, ...rest } = form;
              await api("/products", {
                json: { ...rest, min_c: Number(min_c), max_c: Number(max_c), allowed_excursion_minutes: Number(minutes) },
              });
              setForm(empty);
              await products.reload();
            });
          }}
        >
          <div className="grid items-end gap-4 sm:grid-cols-[2fr_1fr_1fr_1fr]">
            <label className="field">
              Product
              <input {...field("name")} />
            </label>
            <label className="field">
              Lowest °C
              <input type="number" step="0.1" {...field("min_c")} />
            </label>
            <label className="field">
              Highest °C
              <input type="number" step="0.1" {...field("max_c")} />
            </label>
            <label className="field">
              Minutes outside
              <input type="number" min="0" {...field("allowed_excursion_minutes")} />
            </label>
          </div>
          <label className="field">
            Where these limits come from
            <input placeholder="Product leaflet, section 6.4" {...field("source")} />
          </label>
          <Problem message={error} />
          <button className="button justify-self-start" disabled={busy}>
            Add product
          </button>
        </form>
      )}
    </section>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Problem } from "@/components/shell";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { degrees } from "@/lib/model";
import type { DeviceOut, ProductOut, ShipmentOut, ShipmentRow } from "@/lib/types";

export default function NewShipmentPage() {
  const router = useRouter();
  const products = useApi<ProductOut[]>("/products");
  const devices = useApi<DeviceOut[]>("/devices");
  const running = useApi<ShipmentRow[]>("/shipments?active=true");
  const [form, setForm] = useState({ reference: "", product_id: "", device_id: "", origin: "", destination: "" });
  const { busy, error, run } = useAction();
  const field = (name: keyof typeof form) => ({
    required: true,
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [name]: event.target.value }),
  });
  const used = new Set(running.data?.map((s) => s.device.id));
  const free = devices.data?.filter((d) => d.is_active && !used.has(d.id));

  return (
    <form
      className="sheet grid max-w-2xl gap-5 p-6"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const shipment = await api<ShipmentOut>("/shipments", { json: form });
          router.push(`/shipments/${shipment.id}`);
        });
      }}
    >
      <h1>Start a shipment</h1>
      <label className="field">
        Reference
        <input placeholder="PX-2410" {...field("reference")} />
      </label>
      <div className="grid gap-5 sm:grid-cols-2">
        <label className="field">
          From
          <input {...field("origin")} />
        </label>
        <label className="field">
          To
          <input {...field("destination")} />
        </label>
      </div>
      <label className="field">
        Product
        <select {...field("product_id")}>
          <option value="">Choose one</option>
          {products.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}, {degrees(p.min_c, 0)} to {degrees(p.max_c, 0)}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        Device
        <select {...field("device_id")}>
          <option value="">Choose one</option>
          {free?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.label || d.serial} ({d.serial})
            </option>
          ))}
        </select>
        {free?.length === 0 && (
          <span className="hint">
            Every device is on the road.{" "}
            <Link className="link" href="/devices">
              Add a device
            </Link>{" "}
            or finish a trip first.
          </span>
        )}
      </label>
      <Problem message={error ?? products.error ?? devices.error} />
      <button className="button justify-self-start" disabled={busy}>
        Start shipment
      </button>
    </form>
  );
}

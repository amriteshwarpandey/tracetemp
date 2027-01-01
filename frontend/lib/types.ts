// Generated from the backend's OpenAPI document. Do not edit by hand.

export type AlertOut = {
  id: string;
  kind: string;
  severity: string;
  message: string;
  device_id: string;
  shipment_id: string | null;
  detail: Record<string, unknown>;
  created_at: string;
  resolved_at: string | null;
  acknowledged_at: string | null;
};

export type DeviceIn = {
  serial: string;
  label?: string;
};

export type DeviceKey = {
  id: string;
  serial: string;
  label: string;
  is_active: boolean;
  last_seen_at: string | null;
  last_temperature: number | null;
  last_humidity: number | null;
  battery: number | null;
  key: string;
};

export type DeviceOut = {
  id: string;
  serial: string;
  label: string;
  is_active: boolean;
  last_seen_at: string | null;
  last_temperature: number | null;
  last_humidity: number | null;
  battery: number | null;
};

export type ExcursionOut = {
  id: string;
  direction: string;
  started_at: string;
  ended_at: string | null;
  last_seen_at: string;
  peak_c: number;
  severity: string;
};

export type LoginIn = {
  email: string;
  password: string;
};

export type ProductIn = {
  name: string;
  min_c: number;
  max_c: number;
  max_humidity?: number | null;
  allowed_excursion_minutes: number;
  source: string;
};

export type ProductOut = {
  id: string;
  name: string;
  min_c: number;
  max_c: number;
  max_humidity: number | null;
  allowed_excursion_minutes: number;
  source: string;
};

export type RegisterIn = {
  email: string;
  name: string;
  password: string;
};

export type RoleIn = {
  role: "pending" | "viewer" | "operator" | "admin";
};

export type SessionOut = {
  access_token: string;
  token_type?: string;
  user: UserOut;
};

export type ShipmentIn = {
  reference: string;
  product_id: string;
  device_id: string;
  origin: string;
  destination: string;
  started_at?: string | null;
};

export type ShipmentOut = {
  id: string;
  reference: string;
  origin: string;
  destination: string;
  started_at: string;
  ended_at: string | null;
  product: ProductOut;
  device: DeviceOut;
};

export type ShipmentRow = {
  id: string;
  reference: string;
  origin: string;
  destination: string;
  started_at: string;
  ended_at: string | null;
  product: ProductOut;
  device: DeviceOut;
  condition: string;
  excursions: number;
  open_alerts: number;
};

export type UserOut = {
  id: string;
  email: string;
  name: string;
  role: string;
};

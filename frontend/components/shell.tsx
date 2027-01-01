"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApi } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { RequireUser, useSession } from "./session";

export function Shell({ children }: { children: React.ReactNode }) {
  const { user, signOut } = useSession();
  const pathname = usePathname();
  if (pathname === "/login") return children;
  return (
    <RequireUser>
      <header className="bg-case text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 gap-y-1 px-4 py-3 sm:px-6">
          <Link href="/" className="dial text-3xl leading-none focus-visible:outline-white">
            TraceTemp
          </Link>
          {user && user.role !== "pending" && <Tabs admin={user.role === "admin"} pathname={pathname} />}
          <button className="link ml-auto focus-visible:outline-white" title={user?.email} onClick={() => void signOut()}>
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl px-4 pb-20 pt-8 sm:px-6">
        {user?.role === "pending" ? (
          <div className="sheet max-w-xl p-6">
            <h1>Your account is waiting for approval</h1>
            <p className="mt-3">An administrator has to choose what you can see. Load this page again when that is done.</p>
          </div>
        ) : (
          children
        )}
      </main>
    </RequireUser>
  );
}

function Tabs({ admin, pathname }: { admin: boolean; pathname: string }) {
  const { data, reload } = useApi<{ open_alerts: number }>("/overview");
  useLive("/ws", (message) => {
    if (message.type === "alert") void reload();
  });
  const tabs: [string, string][] = [
    ["/", "Shipments"],
    ["/alerts", data?.open_alerts ? `Alerts (${data.open_alerts})` : "Alerts"],
    ["/devices", "Devices and limits"],
  ];
  if (admin) tabs.push(["/people", "People"]);
  return (
    <nav aria-label="Main" className="flex flex-wrap gap-x-6">
      {tabs.map(([href, label]) => (
        <Link
          key={href}
          href={href}
          aria-current={pathname === href ? "page" : undefined}
          className="border-b-2 border-transparent py-1 hover:border-white/50 focus-visible:outline-white aria-[current=page]:border-white aria-[current=page]:font-semibold"
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}

export function Problem({ message }: { message: string | undefined }) {
  return message ? (
    <p role="alert" className="error">
      {message}
    </p>
  ) : null;
}

export const useCanOperate = () => ["operator", "admin"].includes(useSession().user?.role ?? "");

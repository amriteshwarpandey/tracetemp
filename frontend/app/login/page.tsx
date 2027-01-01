import type { Metadata } from "next";
import { SignIn } from "@/components/sign-in";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <main className="grid min-h-dvh md:grid-cols-[1.3fr_1fr]">
      <div className="relative flex flex-col justify-between gap-12 overflow-hidden bg-paper p-8 md:p-12">
        <p className="dial text-3xl">TraceTemp</p>
        {/* One trip on recorder paper: steady, then the cooling fails. */}
        <svg viewBox="0 0 600 220" className="w-full" aria-hidden="true">
          {Array.from({ length: 21 }, (_, i) => (
            <line key={i} x1={i * 30} x2={i * 30} y1="0" y2="220" stroke="#d3e3eb" />
          ))}
          {Array.from({ length: 12 }, (_, i) => (
            <line key={i} x1="0" x2="600" y1={i * 20} y2={i * 20} stroke="#d3e3eb" />
          ))}
          <rect x="0" y="100" width="600" height="80" fill="#d5ecdf" />
          <path
            d="M0 146l25-6 22 9 26-12 24 8 25-7 24 11 26-9 24 5 25-8 24 9 26-6 24 4 25-9 24 3 26-8 20-14 18-14"
            fill="none"
            stroke="#0e3a53"
            strokeWidth="3.5"
            strokeLinejoin="round"
          />
          <path d="M408 102l22-24 26-20 28-15 30-10 30-6 56-4" fill="none" stroke="#c21f36" strokeWidth="3.5" strokeLinejoin="round" />
        </svg>
        <div>
          <h1 className="max-w-[18ch] !text-4xl sm:!text-5xl">Hear about a warm truck while there is still time</h1>
          <p className="mt-4 max-w-[50ch] text-lg text-soft">
            TraceTemp records the temperature of every cold shipment, warns before a limit is crossed, and keeps the
            proof for the people who release the goods.
          </p>
        </div>
      </div>
      <div className="flex items-center p-8 md:p-12">
        <SignIn
          demo={[
            { email: "operator@example.com", label: "Operator" },
            { email: "viewer@example.com", label: "Viewer" },
            { email: "admin@example.com", label: "Administrator" },
          ]}
        />
      </div>
    </main>
  );
}

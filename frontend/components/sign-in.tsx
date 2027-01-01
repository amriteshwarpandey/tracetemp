"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAction } from "@/lib/hooks";
import { useSession } from "./session";

/** Only paths on this site, so a crafted link cannot send people elsewhere after signing in. */
function safeNext(): string {
  const next = new URLSearchParams(window.location.search).get("next") ?? "/";
  return next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? next : "/";
}

export function SignIn({ demo }: { demo: { email: string; label: string }[] }) {
  const { user, signIn } = useSession();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const { busy, error, run, clear } = useAction();

  useEffect(() => {
    if (user) router.replace(safeNext());
  }, [user, router]);

  const field = (name: keyof typeof form) => ({
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: event.target.value }),
  });

  return (
    <form
      className="grid w-full gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        const { name, ...rest } = form;
        void run(() => signIn(mode, mode === "login" ? rest : { name, ...rest }));
      }}
    >
      {mode === "register" && (
        <label className="field">
          Your name
          <input required autoComplete="name" {...field("name")} />
        </label>
      )}
      <label className="field">
        Email
        <input required type="email" autoComplete="email" {...field("email")} />
      </label>
      <label className="field">
        Password
        <input
          required
          type="password"
          minLength={mode === "register" ? 10 : undefined}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          {...field("password")}
        />
        {mode === "register" && <span className="hint">At least 10 characters</span>}
      </label>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button className="button" disabled={busy}>
        {mode === "login" ? "Sign in" : "Create account"}
      </button>
      <button
        type="button"
        className="link justify-self-start"
        onClick={() => {
          clear();
          setMode(mode === "login" ? "register" : "login");
        }}
      >
        {mode === "login" ? "Create an account instead" : "I already have an account"}
      </button>
      {process.env.NEXT_PUBLIC_DEMO !== "off" && (
        <div className="demo">
          <p>Demo accounts, if the demo data is loaded:</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {demo.map((account) => (
              <button
                key={account.email}
                type="button"
                className="button quiet"
                disabled={busy}
                onClick={() => run(() => signIn("login", { email: account.email, password: "demo-password" }))}
              >
                {account.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </form>
  );
}

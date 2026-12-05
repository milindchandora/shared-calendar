"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { API_URL, ApiError, makeApi } from "@/lib/api";
import type { AppUser } from "@/lib/types";

export default function ConnectClaude({ token, me }: { token: string; me: AppUser }) {
  const api = useMemo(() => makeApi(token), [token]);
  const [key, setKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const config = JSON.stringify(
    {
      mcpServers: {
        "shared-calendar": {
          command: "C:\\path\\to\\shared-calendar\\mcp_server\\.venv\\Scripts\\python.exe",
          args: ["C:\\path\\to\\shared-calendar\\mcp_server\\server.py"],
          env: {
            CALENDAR_API_URL: API_URL,
            CALENDAR_API_KEY: key ?? "<generate a key above>",
            DEFAULT_TZ: "Asia/Kolkata",
          },
        },
      },
    },
    null,
    2,
  );

  async function generate() {
    if (me.has_api_key && !key && !window.confirm("This replaces your existing key; Claude will need the new one. Continue?")) return;
    setBusy(true);
    setErr(null);
    try {
      setKey((await api.regenerateKey()).api_key);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Could not create a key.");
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    await navigator.clipboard.writeText(config);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6 text-slate-900">
      <Link href="/" className="text-sm text-indigo-700 hover:underline">
        ← Back to calendar
      </Link>
      <h1 className="text-2xl font-semibold">Connect Claude Desktop</h1>
      <p className="text-sm text-slate-600">
        Signed in as <strong>{me.email}</strong>. Your personal key lets Claude add, edit and remove events on the
        shared calendar <em>as you</em>. Voice and text commands happen inside Claude Desktop, not on this site.
      </p>

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold">1. Generate your personal API key</h2>
        <button
          onClick={generate}
          disabled={busy}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {busy ? "Generating…" : me.has_api_key || key ? "Regenerate key" : "Generate key"}
        </button>
        {key && (
          <div className="rounded-md bg-amber-50 p-3 text-sm">
            <p className="font-medium text-amber-900">Copy it now. It is shown only once.</p>
            <code className="mt-1 block break-all font-mono text-xs">{key}</code>
          </div>
        )}
        {err && <p className="text-sm text-red-700">{err}</p>}
      </section>

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold">2. Add this to claude_desktop_config.json</h2>
        <p className="text-sm text-slate-600">
          Claude Desktop → Settings → Developer → <em>Edit Config</em>. Replace <code>C:\path\to\shared-calendar</code>{" "}
          with where you cloned the repo, save, then fully quit and reopen Claude Desktop.
        </p>
        <pre className="overflow-x-auto rounded-md bg-slate-900 p-4 text-xs text-slate-100">{config}</pre>
        <button onClick={copy} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100">
          {copied ? "Copied ✓" : "Copy config"}
        </button>
      </section>
    </main>
  );
}

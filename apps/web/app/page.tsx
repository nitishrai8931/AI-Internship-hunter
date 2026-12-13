import { Compass, Database, Layers, Monitor, Server } from "lucide-react";
import Refresh from "./refresh";
import { summarize } from "./status";

export const dynamic = "force-dynamic";

async function probe() {
  const origin = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";
  try {
    const res = await fetch(origin + "/health", {
      cache: "no-store", signal: AbortSignal.timeout(9000), redirect: "error"
    });
    const { status, checks } = await res.json();
    if (res.status === 200 && status === "ok" && checks?.postgres === "ok" && checks?.redis === "ok")
      return [true, true, true];
    if (res.status === 503 && status === "degraded" && checks)
      return [true, checks.postgres === "ok", checks.redis === "ok"];
  } catch {
    // Never render network errors or private hostnames.
  }
  return [false, false, false];
}

export default async function Home() {
  const [api, db, redis] = await probe();
  const ready = api && db && redis;
  const rows = [
    { icon: Monitor, label: "Web interface", ok: true },
    { icon: Server, label: "FastAPI", ok: api },
    { icon: Database, label: "PostgreSQL", ok: api ? db : null },
    { icon: Layers, label: "Redis", ok: api ? redis : null },
  ];
  return <main className="max-w-3xl mx-auto px-5 py-9">
    <header className="flex items-center gap-3 font-semibold tracking-tight">
      <Compass className="rounded-xl bg-indigo-600 text-white p-2" size={40}/>
      AI Internship Hunter
    </header>
    <section className="mt-16 sm:mt-24">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs tracking-widest font-mono uppercase">Local system status</span>
        <Refresh/>
      </div>
      <h1 role="status" className="mt-6 mb-9 text-4xl sm:text-5xl tracking-tight font-semibold">
        {summarize(api, db, redis)}<span className={ready ? "text-emerald-500" : "text-orange-500"}>.</span>
      </h1>
      <ul className="rounded-2xl border border-current/10 bg-white dark:bg-slate-900 px-5 shadow-sm">
        {rows.map(({icon: Icon, label, ok}) => <li key={label}
          className="flex items-center gap-3 py-5 border-b last:border-none border-current/10">
          <Icon size={20} className="opacity-60"/>{label}
          <span className="ml-auto flex items-center gap-2 text-sm">
            <span className={"size-2 rounded-full " + (ok === null ? "bg-gray-400" : ok ? "bg-emerald-500" : "bg-orange-500")}/>
            {ok === null ? "Unknown" : ok ? "Online" : "Offline"}
          </span>
        </li>)}
      </ul>
      <p className="mt-5 text-sm opacity-70">Last checked {new Date().toISOString().slice(11,19)} UTC</p>
    </section>
  </main>;
}

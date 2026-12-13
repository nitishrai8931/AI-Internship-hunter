"use client";
import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { RefreshCw } from "lucide-react";

export default function Refresh() {
  const router = useRouter();
  const [busy, start] = useTransition();
  return <button disabled={busy} onClick={() => start(() => router.refresh())}
    className="flex items-center gap-2 rounded-full border border-current/20 px-4 py-2 text-sm hover:bg-current/5 cursor-pointer">
    <RefreshCw size={15} className={busy ? "motion-safe:animate-spin" : ""}/>
    {busy ? "Checking…" : "Check again"}
  </button>;
}

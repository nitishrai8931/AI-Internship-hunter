export function summarize(api: boolean, postgres: boolean, redis: boolean) {
  if (!api) return "API unavailable";
  return postgres && redis ? "All systems operational" : "Service disruption";
}

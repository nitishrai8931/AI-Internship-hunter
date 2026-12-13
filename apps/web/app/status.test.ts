import { expect, test } from "vitest";
import { summarize } from "./status";

test("requires both dependencies", () => {
  expect(summarize(true, true, true)).toBe("All systems operational");
  expect(summarize(true, false, true)).toBe("Service disruption");
  expect(summarize(true, true, false)).toBe("Service disruption");
});
test("reports unreachable API", () => {
  expect(summarize(false, false, false)).toBe("API unavailable");
});

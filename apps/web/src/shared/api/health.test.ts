import { afterEach, describe, expect, it, vi } from "vitest";
import { getHealth } from "./health";

afterEach(() => vi.unstubAllGlobals());

describe("health contract", () => {
  it("accepts a healthy response", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"status":"ok"}')));
    expect(await getHealth()).toBe(true);
  });
  it("rejects a failed response", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 503 })));
    expect(await getHealth()).toBe(false);
  });
  it("rejects unexpected data", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"status":"unknown"}')));
    expect(await getHealth()).toBe(false);
  });
});

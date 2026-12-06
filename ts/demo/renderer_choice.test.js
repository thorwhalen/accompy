import { describe, expect, it } from "vitest";
import { closeRenderer, creditsText, prepareRenderer } from "./renderer_choice.js";

const context = /** @type {BaseAudioContext} */ ({});
const oscillator = { createRenderer: () => ({ name: "oscillator", play() {}, allOff() {} }) };
const named = (name, extra = {}) => ({ createRenderer: () => ({ name, play() {}, allOff() {}, ...extra }) });

describe("prepareRenderer", () => {
  it("uses the injected module when it loads", async () => {
    const { renderer, notice } = await prepareRenderer(Promise.resolve(named("injected", { load: async () => true })), oscillator, context);
    expect(renderer.name).toBe("injected");
    expect(notice).toBe("");
  });
  it("falls back when the import fails", async () => {
    const { renderer, notice } = await prepareRenderer(Promise.reject(new Error("404")), oscillator, context);
    expect(renderer.name).toBe("oscillator");
    expect(notice).toMatch(/404/);
  });
  it("falls back when the module has no createRenderer", async () => {
    const { renderer, notice } = await prepareRenderer(Promise.resolve({}), oscillator, context);
    expect(renderer.name).toBe("oscillator");
    expect(notice).toMatch(/no createRenderer/);
  });
  it("falls back when createRenderer throws, load rejects, or load reports failure", async () => {
    const throws = { createRenderer: () => { throw new Error("boom"); } };
    const rejects = named("x", { load: async () => { throw new Error("no worklet"); } });
    const fails = named("x", { load: async () => false, status: { message: "bank 404" } });
    for (const [module, why] of [[throws, /boom/], [rejects, /no worklet/], [fails, /bank 404/]]) {
      const { renderer, notice } = await prepareRenderer(Promise.resolve(module), oscillator, context);
      expect(renderer.name).toBe("oscillator");
      expect(notice).toMatch(why);
    }
  });
  it("closes the injected renderer it abandons, and not the one it keeps", async () => {
    const closed = [];
    const rejects = named("bad", { load: async () => false, close: () => closed.push("bad") });
    await prepareRenderer(Promise.resolve(rejects), oscillator, context);
    expect(closed).toEqual(["bad"]);
    const keeps = named("good", { load: async () => true, close: () => closed.push("good") });
    await prepareRenderer(Promise.resolve(keeps), oscillator, context);
    expect(closed).toEqual(["bad"]);
  });
  it("falls back even when the abandoned renderer's close throws", async () => {
    const bad = named("bad", { load: async () => false, close: () => { throw new Error("close failed"); } });
    const { renderer } = await prepareRenderer(Promise.resolve(bad), oscillator, context);
    expect(renderer.name).toBe("oscillator");
  });
});

describe("closeRenderer", () => {
  it("calls close when there is one, and tolerates none", async () => {
    let calls = 0;
    await closeRenderer({ close: () => calls++ });
    await closeRenderer({});
    await closeRenderer(null);
    expect(calls).toBe(1);
  });
});

describe("creditsText", () => {
  const SALAMANDER = "Salamander Grand Piano by Alexander Holm (CC BY 3.0, https://example.org/salamander)";
  it("joins the credits of a renderer that has them", () => {
    expect(creditsText({ credits: [SALAMANDER, "Drums: public domain"] })).toBe(`${SALAMANDER} · Drums: public domain`);
  });
  it("is empty for a renderer without the field, or with nothing usable in it", () => {
    for (const renderer of [{}, null, undefined, { credits: [] }, { credits: "Salamander" }, { credits: [3, null, "  "] }]) {
      expect(creditsText(renderer)).toBe("");
    }
  });
  it("keeps the strings of a mixed list", () => {
    expect(creditsText({ credits: [" a ", 7, "b"] })).toBe("a · b");
  });
  it("credits the renderer that plays: the fallback after a failed load has none", async () => {
    const asked = named("sampled", { credits: [SALAMANDER], load: async () => false });
    const { renderer } = await prepareRenderer(Promise.resolve(asked), oscillator, context);
    expect(creditsText(renderer)).toBe("");
    const kept = named("sampled", { credits: [SALAMANDER], load: async () => true });
    expect(creditsText((await prepareRenderer(Promise.resolve(kept), oscillator, context)).renderer)).toBe(SALAMANDER);
  });
});

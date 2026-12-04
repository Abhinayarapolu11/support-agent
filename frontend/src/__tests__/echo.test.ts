// Added in the code review (not part of the original spec): echo filtering for voice on speakers.
import { describe, expect, it } from "vitest";
import { isBargeIn, isEcho, shouldDropFinal } from "@/voice/echo";

const SPOKEN = "You're on the Pro plan. Your contract is active. Shall I go ahead? Reply yes or no.";

describe("voice echo filter", () => {
  it("recognises the agent's own words", () => {
    expect(isEcho("your contract is active", SPOKEN)).toBe(true);
    expect(isEcho("I want a refund for my last invoice", SPOKEN)).toBe(false);
    expect(isEcho("anything", "")).toBe(false);
  });

  it("only barges in on two or more new words", () => {
    expect(isBargeIn("contract is active", SPOKEN)).toBe(false);
    expect(isBargeIn("stop", SPOKEN)).toBe(false);
    expect(isBargeIn("wait cancel that refund", SPOKEN)).toBe(true);
  });

  it("never drops short replies and only drops while the agent is audible", () => {
    expect(shouldDropFinal("yes", SPOKEN, true)).toBe(false);
    expect(shouldDropFinal("reply yes or no", SPOKEN, true)).toBe(true);
    expect(shouldDropFinal("reply yes or no", SPOKEN, false)).toBe(false);
  });
});

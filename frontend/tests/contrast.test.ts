import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../src/styles.css", import.meta.url), "utf8");

function token(name: string): string {
  const match = css.match(new RegExp(`--${name}:\\s*(#[\\da-fA-F]{6})`));
  if (!match) throw new Error(`Missing color token --${name}`);
  return match[1];
}

function luminance(hex: string): number {
  const channels = hex.slice(1).match(/.{2}/g);
  if (!channels) throw new Error(`Invalid hex color ${hex}`);
  const linear = channels.map((channel) => {
    const value = parseInt(channel, 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
}

function contrast(foreground: string, background: string): number {
  const light = Math.max(luminance(foreground), luminance(background));
  const dark = Math.min(luminance(foreground), luminance(background));
  return (light + 0.05) / (dark + 0.05);
}

describe("design token contrast", () => {
  it("keeps normal text and navigation colors at WCAG AA contrast", () => {
    const pairs: [string, string][] = [
      ["text", "surface"],
      ["text-secondary", "surface"],
      ["muted", "surface"],
      ["accent", "surface"],
      ["sidebar-text", "sidebar-bg"],
      ["sidebar-muted", "sidebar-bg"],
      ["status-green", "surface"],
      ["status-yellow", "surface"],
      ["status-orange", "surface"],
      ["status-red", "surface"],
      ["review", "surface"],
    ];
    for (const [foreground, background] of pairs) {
      expect(contrast(token(foreground), token(background)), `${foreground} on ${background}`).toBeGreaterThanOrEqual(4.5);
    }
  });
});

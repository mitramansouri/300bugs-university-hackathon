// PlaybackClock with stub video elements (specs/005-video-review FR-002–FR-003, SC-003).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PlaybackClock } from "../src/playback/PlaybackClock";

class StubVideo {
  currentTime = 0;
  paused = true;
  ended = false;
  duration = 60;
  private listeners: Record<string, Array<() => void>> = {};
  addEventListener(ev: string, fn: () => void) {
    (this.listeners[ev] ??= []).push(fn);
  }
  removeEventListener(ev: string, fn: () => void) {
    this.listeners[ev] = (this.listeners[ev] ?? []).filter((f) => f !== fn);
  }
  fire(ev: string) {
    (this.listeners[ev] ?? []).slice().forEach((f) => f());
  }
  play() {
    this.paused = false;
    return Promise.resolve();
  }
  pause() {
    this.paused = true;
  }
}

let frames: Array<() => void> = [];
const runFrame = () => {
  const pending = frames;
  frames = [];
  pending.forEach((f) => f());
};

beforeEach(() => {
  frames = [];
  vi.stubGlobal("requestAnimationFrame", (cb: () => void) => frames.push(cb));
  vi.stubGlobal("cancelAnimationFrame", () => undefined);
});
afterEach(() => vi.unstubAllGlobals());

function setup() {
  const master = new StubVideo();
  const follower = new StubVideo();
  const clock = new PlaybackClock();
  clock.attach(master as unknown as HTMLVideoElement, follower as unknown as HTMLVideoElement);
  return { master, follower, clock };
}

describe("PlaybackClock", () => {
  it("plays and pauses both videos", async () => {
    const { master, follower, clock } = setup();
    await clock.play();
    expect(master.paused).toBe(false);
    expect(follower.paused).toBe(false);
    clock.pause();
    expect(master.paused).toBe(true);
    expect(follower.paused).toBe(true);
  });

  it("corrects the follower only when drift exceeds 0.15 s", async () => {
    const { master, follower, clock } = setup();
    await clock.play();
    master.currentTime = 10;
    follower.currentTime = 9.9; // 0.1 s: within tolerance
    runFrame();
    expect(follower.currentTime).toBe(9.9);
    follower.currentTime = 9.7; // 0.3 s: corrected
    runFrame();
    expect(follower.currentTime).toBe(10);
  });

  it("seeks both videos and resumes only after both arrive", async () => {
    const { master, follower, clock } = setup();
    await clock.play();
    const done = clock.seek(24);
    expect(master.currentTime).toBe(24);
    expect(follower.currentTime).toBe(24);
    expect(master.paused).toBe(true);
    master.fire("seeked");
    follower.fire("seeked");
    await done;
    expect(master.paused).toBe(false);
    expect(follower.paused).toBe(false);
  });

  it("notifies subscribers with the master time", () => {
    const { master, clock } = setup();
    const seen: number[] = [];
    clock.subscribe((t) => seen.push(t));
    master.currentTime = 5;
    runFrame();
    expect(seen.at(-1)).toBe(5);
  });
});

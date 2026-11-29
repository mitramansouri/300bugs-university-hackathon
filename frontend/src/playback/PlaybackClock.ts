// Keeps the original (master) and processed (follower) videos in step (research R6,
// constitution Principle V). Everything time-driven in the UI reads this one clock.
const MAX_DRIFT_SEC = 0.15;

type Listener = (time: number, playing: boolean) => void;

function waitSeeked(v: HTMLVideoElement, timeoutMs = 1500): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      v.removeEventListener("seeked", done);
      clearTimeout(timer);
      resolve();
    };
    const timer = setTimeout(done, timeoutMs);
    v.addEventListener("seeked", done);
  });
}

export class PlaybackClock {
  private master: HTMLVideoElement | null = null;
  private follower: HTMLVideoElement | null = null;
  private raf = 0;
  private seeking = false;
  private lastEmit = { time: -1, playing: false };
  private listeners = new Set<Listener>();

  attach(master: HTMLVideoElement, follower: HTMLVideoElement): void {
    this.detach();
    this.master = master;
    this.follower = follower;
    master.addEventListener("ended", this.onEnded);
    this.raf = requestAnimationFrame(this.tick);
  }

  detach(): void {
    cancelAnimationFrame(this.raf);
    this.master?.removeEventListener("ended", this.onEnded);
    this.master = this.follower = null;
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  }

  get time(): number {
    return this.master?.currentTime ?? 0;
  }

  get playing(): boolean {
    return !!this.master && !this.master.paused;
  }

  async play(): Promise<void> {
    if (!this.master || !this.follower) return;
    if (this.master.ended) await this.seek(0);
    this.follower.currentTime = this.master.currentTime;
    await Promise.allSettled([this.master.play(), this.follower.play()]);
  }

  pause(): void {
    if (!this.master || !this.follower) return;
    this.master.pause();
    this.follower.pause();
    this.follower.currentTime = this.master.currentTime;
  }

  toggle(): void {
    if (this.playing) this.pause();
    else void this.play();
  }

  /** Seek both videos; resume only after both have arrived (spec edge case "seek while playing"). */
  async seek(t: number): Promise<void> {
    const m = this.master;
    const f = this.follower;
    if (!m || !f) return;
    const duration = Number.isFinite(m.duration) ? m.duration : t;
    const target = Math.max(0, Math.min(t, Math.max(0, duration - 0.05)));
    const wasPlaying = !m.paused;
    this.seeking = true;
    m.pause();
    f.pause();
    const arrived = Promise.all([waitSeeked(m), waitSeeked(f)]);
    m.currentTime = target;
    f.currentTime = target;
    this.emit(target, wasPlaying, true);
    await arrived;
    this.seeking = false;
    if (wasPlaying) await this.play();
  }

  private onEnded = () => {
    this.follower?.pause();
    this.emit(this.time, false, true);
  };

  private tick = () => {
    const m = this.master;
    const f = this.follower;
    if (m && f) {
      const t = m.currentTime;
      if (!this.seeking && !m.paused) {
        if (Math.abs(f.currentTime - t) > MAX_DRIFT_SEC) f.currentTime = t;
        if (f.paused && !f.ended) void f.play().catch(() => undefined);
      }
      this.emit(t, !m.paused);
    }
    this.raf = requestAnimationFrame(this.tick);
  };

  private emit(time: number, playing: boolean, force = false): void {
    if (!force && Math.abs(time - this.lastEmit.time) < 0.03 && playing === this.lastEmit.playing) return;
    this.lastEmit = { time, playing };
    this.listeners.forEach((fn) => fn(time, playing));
  }
}

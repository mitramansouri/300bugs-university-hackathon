import { useEffect, useRef, useState } from "react";
import type { PlaybackClock } from "../playback/PlaybackClock";

interface Props {
  clock: PlaybackClock;
  originalUrl: string;
  processedUrl: string;
}

/** Original and processed videos side by side, driven by one clock (spec FR-016). */
export function VideoPair({ clock, originalUrl, processedUrl }: Props) {
  const orig = useRef<HTMLVideoElement>(null);
  const proc = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (orig.current && proc.current) clock.attach(orig.current, proc.current);
    return () => clock.detach();
  }, [clock, originalUrl, processedUrl]);

  const onError = () => setError("A video could not be loaded. Is the backend running?");

  return (
    <div className="video-pair">
      <figure className="video-box">
        <video ref={orig} src={originalUrl} muted playsInline preload="auto" onClick={() => clock.toggle()} onError={onError} />
        <figcaption>Original video</figcaption>
      </figure>
      <figure className="video-box">
        <video ref={proc} src={processedUrl} muted playsInline preload="auto" onClick={() => clock.toggle()} onError={onError} />
        <figcaption>
          Cracks highlighted <span className="swatch swatch-crack" aria-hidden />
        </figcaption>
      </figure>
      {error && <p className="banner banner-error">{error}</p>}
    </div>
  );
}

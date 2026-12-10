/** The pygame client's sound effects, with mute and volume kept in localStorage. */

const FILES = {
  drop: "assets/sounds/carddrop.wav",
  shuffle: "assets/sounds/cardsShuffling.wav",
} as const;

export type SoundName = keyof typeof FILES;

const MUTED_KEY = "sm.muted";
const VOLUME_KEY = "sm.volume";

export class Sounds {
  private cache = new Map<SoundName, HTMLAudioElement>();
  muted = localStorage.getItem(MUTED_KEY) === "1";
  volume = clamp(Number(localStorage.getItem(VOLUME_KEY) ?? "0.6"));

  play(name: SoundName): void {
    if (this.muted || this.volume === 0) return;
    let base = this.cache.get(name);
    if (!base) {
      base = new Audio(FILES[name]);
      base.preload = "auto";
      this.cache.set(name, base);
    }
    // A fresh copy per play lets quick moves overlap instead of cutting each other off.
    const audio = base.cloneNode() as HTMLAudioElement;
    audio.volume = this.volume;
    audio.play().catch(() => {}); // autoplay rules may block sound before the first tap
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    localStorage.setItem(MUTED_KEY, muted ? "1" : "0");
  }

  setVolume(volume: number): void {
    this.volume = clamp(volume);
    localStorage.setItem(VOLUME_KEY, String(this.volume));
  }
}

function clamp(v: number): number {
  return Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 0.6;
}

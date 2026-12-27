// Keeps the 3D map responsive on slow graphics: fewer pixels when drawing stays slow,
// full sharpness again once it is fast. Times are in milliseconds.

const SLOW = 60; // slow enough to draw below the screen's own sharpness
const FAST = 19;
const CHOPPY = 22; // slow enough to give up sharpness the screen doesn't strictly need
const CRAWL = 60;

export class Pace {
  /** plain is one dot for each dot of the screen. Start and full can be sharper, for smoother lines. */
  constructor({ start, plain, full }) {
    this.full = full;
    this.plain = plain;
    this.lowest = plain > 1 ? 1 : 0.7;
    this.sharpness = start;
    this.patience = 4000; // fast time needed before trying a sharper picture
    this.reset();
  }

  /** Forget what was measured, for example after the tab was hidden. */
  reset() {
    this.cost = 16;
    this.slowFor = 0;
    this.fastFor = 0;
    this.long = 0;
  }

  /** How long to rest before the next frame, so clicks still land at once. */
  get rest() { return this.cost > CRAWL ? 40 : 0; }

  /** Take the time the last frame needed. Returns the sharpness to draw with. */
  frame(ms) {
    // One long gap is a hidden tab or a hitch. Several in a row is a slow machine.
    this.long = ms > 250 ? this.long + 1 : 0;
    if (this.long && this.long < 4) return this.sharpness;
    const took = Math.min(ms, 250);
    this.cost += (took - this.cost) * 0.15;
    const extra = this.sharpness > this.plain;
    this.slowFor = this.cost > (extra ? CHOPPY : SLOW) ? this.slowFor + took : 0;
    this.fastFor = this.cost < FAST ? this.fastFor + took : 0;
    if (this.slowFor > (extra ? 600 : 2000) && this.sharpness > this.lowest) {
      // Slow again soon after sharpening: wait longer before the next try.
      if (this.raised) this.patience = Math.min(120000, this.patience * 3);
      const again = this.raised;
      this.raised = false;
      this.sharpness = Math.max(extra ? this.plain : this.lowest, this.sharpness * 0.7);
      // Extra sharpness failed twice, so settle here: switching back and forth would show.
      if (extra && again) this.full = this.sharpness;
      this.slowFor = 0;
    } else if (this.fastFor > this.patience && this.sharpness < this.full) {
      this.raised = true;
      this.sharpness = Math.min(this.full, this.sharpness / 0.7);
      this.fastFor = 0;
    }
    return this.sharpness;
  }
}

// Keeps the 3D map responsive on slow graphics: fewer pixels when drawing stays slow,
// full sharpness again once it is fast. Times are in milliseconds.

const SLOW = 60;
const FAST = 25;
const LOWEST = 0.7;

export class Pace {
  constructor(full) {
    this.full = full;
    this.sharpness = full;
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
  get rest() { return this.cost > SLOW ? 40 : 0; }

  /** Take the time the last frame needed. Returns the sharpness to draw with. */
  frame(ms) {
    // One long gap is a hidden tab or a hitch. Several in a row is a slow machine.
    this.long = ms > 250 ? this.long + 1 : 0;
    if (this.long && this.long < 4) return this.sharpness;
    const took = Math.min(ms, 250);
    this.cost += (took - this.cost) * 0.15;
    this.slowFor = this.cost > SLOW ? this.slowFor + took : 0;
    this.fastFor = this.cost < FAST ? this.fastFor + took : 0;
    if (this.slowFor > 2000 && this.sharpness > LOWEST) {
      // Slow again soon after sharpening: wait longer before the next try.
      if (this.raised) this.patience = Math.min(120000, this.patience * 3);
      this.raised = false;
      this.sharpness = Math.max(LOWEST, this.sharpness * 0.7);
      this.slowFor = 0;
    } else if (this.fastFor > this.patience && this.sharpness < this.full) {
      this.raised = true;
      this.sharpness = Math.min(this.full, this.sharpness / 0.7);
      this.fastFor = 0;
    }
    return this.sharpness;
  }
}

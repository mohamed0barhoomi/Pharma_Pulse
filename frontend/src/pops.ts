// Explanation bubbles ("How it is calculated", sync details) open centred under their button.
// Near the edge of the window they were cut off. This slides a bubble sideways just enough to stay fully visible.
// The place is worked out when the pointer enters the tile or card, while the bubble is still hidden,
// so the bubble opens with its usual little rise and never has to slide in front of the reader.
let last: Element | null = null;

function place(wrap: Element) {
  const pop = wrap.querySelector<HTMLElement>(":scope > .pop");
  if (!pop) return;
  const w = wrap.getBoundingClientRect(), width = pop.offsetWidth; // offsetWidth ignores the opening animation
  if (!width) return;
  const left = pop.classList.contains("pop-left") ? w.right - width : w.left + w.width / 2 - width / 2;
  const page = document.documentElement.clientWidth, pad = 10;
  const side = document.querySelector(".side")?.getBoundingClientRect();
  const leftLimit = side && w.bottom < side.bottom ? side.right + pad : pad; // the menu stays readable too
  let shift = 0;
  if (left + width > page - pad) shift = page - pad - (left + width);
  if (left + shift < leftLimit) shift = leftLimit - left;
  const value = `${Math.round(shift)}px`;
  if (pop.style.getPropertyValue("--shift") !== value) pop.style.setProperty("--shift", value);
}

function seen(e: Event) {
  const at = e.target as Element | null;
  const home = at?.closest?.(".kpi, .card, .top, .filters") ?? at?.closest?.(".pop-wrap") ?? null;
  if (home === last) return;
  last = home;
  if (!home) return;
  if (home.matches(".pop-wrap")) place(home);
  else home.querySelectorAll(".pop-wrap").forEach(place);
}

document.addEventListener("pointerover", seen, { passive: true });
document.addEventListener("focusin", seen);

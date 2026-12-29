"use strict";
/* The desk photo in the hero. Each object on it is a button that runs the real tool with the example request. */
(() => {
  const $ = id => document.getElementById(id);
  const hero = document.querySelector(".hero"), results = $("results");
  if (!hero) return;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  let want = null;
  document.querySelector(".overlay").hidden = false;
  hero.querySelectorAll(".spot").forEach(spot => {
    const lift = hero.querySelector(`.lift[data-k="${spot.dataset.k}"]`);
    const set = on => lift && lift.classList.toggle("up", on);
    spot.addEventListener("pointerenter", () => set(true));
    spot.addEventListener("pointerleave", () => set(false));
    spot.addEventListener("focus", () => set(true));
    spot.addEventListener("blur", () => set(false));
    spot.addEventListener("click", () => {
      want = spot.dataset.k;
      if (!loadExample(0)) return;
      $("analyse").click();
      $("analyser").scrollIntoView();
    });
  });

  function count(node, to) {
    if (calm) return;
    const start = performance.now();
    const step = now => { const t = Math.min(1, (now - start) / 500); node.textContent = Math.round(to * t); if (t < 1) requestAnimationFrame(step); };
    node.textContent = 0; requestAnimationFrame(step);
    setTimeout(() => { node.textContent = to; }, 600);
  }

  /* after the results appear: count up, then go to the part that matches the object that was pressed */
  new MutationObserver(() => {
    results.querySelectorAll(".stat b:not([data-done])").forEach(b => { b.dataset.done = 1; count(b, +b.textContent); });
    if (!want || !$("resTitle")) return;
    const k = want; want = null;
    setTimeout(() => {
      const column = results.querySelector(`.cols .card:has(> .${CSS.escape(k)})`);
      const brief = k === "paper" && results.querySelector(".brief");
      (column || brief || $("resTitle")).scrollIntoView({ block: column ? "center" : "start" });
    }, 80);
  }).observe(results, { childList: true });

  /* how far the hero has been scrolled, 0 to 1; style.css fades it with this */
  const fade = () => hero.style.setProperty("--fade", Math.min(1, Math.max(0, scrollY / (hero.offsetHeight * .85))).toFixed(3));
  addEventListener("scroll", fade, { passive: true }); fade();

  /* the photo follows the mouse a little */
  const top = document.querySelector("header");
  const solid = () => top.classList.toggle("solid", scrollY > 8);
  addEventListener("scroll", solid, { passive: true }); solid();
  if (!calm && matchMedia("(pointer: fine)").matches) {
    let frame;
    hero.addEventListener("pointermove", e => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = hero.getBoundingClientRect();
        hero.style.setProperty("--mx", ((e.clientX - r.left) / r.width - .5).toFixed(3));
        hero.style.setProperty("--my", ((e.clientY - r.top) / r.height - .5).toFixed(3));
      });
    });
  }
})();

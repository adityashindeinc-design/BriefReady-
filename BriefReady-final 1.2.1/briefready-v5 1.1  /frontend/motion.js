"use strict";
/* Extras only. Everything works if this file or its libraries fail to load. */
(() => {
  const $ = id => document.getElementById(id);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (window.Lenis && !calm) {
    new Lenis({ autoRaf: true, anchors: { offset: -76 }, allowNestedScroll: true, stopInertiaOnNavigate: true });
  }

  /* phone: a bottom button while the analyser and saved list are off screen */
  if ("IntersectionObserver" in window) {
    const seen = new Set();
    const watch = new IntersectionObserver(entries => {
      entries.forEach(e => seen[e.isIntersecting ? "add" : "delete"](e.target));
      $("stickyCta").classList.toggle("show", !seen.size);
    });
    [document.querySelector(".hero .btn-primary"), $("analyser"), $("saved-briefs"), document.querySelector("footer")].forEach(n => watch.observe(n));
  }

  /* rows slide up the first time they are scrolled into view; never hidden if this does not run */
  if ("IntersectionObserver" in window && !calm) {
    const reveal = new IntersectionObserver(entries => entries.forEach(e => {
      if (!e.isIntersecting) return;
      reveal.unobserve(e.target);
      e.target.animate?.([{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }], { duration: 500, easing: "ease-out" });
    }), { threshold: .2 });
    document.querySelectorAll(".rows > div, .how li, #saved-briefs .card").forEach(n => reveal.observe(n));
  }

  let dismissed = false;
  try { dismissed = !!localStorage.getItem("notice"); } catch (e) {}
  // wait for a scroll, so it does not cover the desk scene on first view
  if (!dismissed) addEventListener("scroll", () => { $("notice").hidden = false; }, { once: true, passive: true });
  $("noticeOk").onclick = () => { $("notice").hidden = true; try { localStorage.setItem("notice", "ok"); } catch (e) {} };
})();

// The name card drops onto the page and the tape is pressed down over it.
// How it looks is in site.css. On a screen where the card is visible straight
// away the stylesheet plays it on load by itself. Where the card starts below
// the fold, as on a short screen, this holds it back until it is scrolled to.
(function () {
  "use strict";

  var card = document.querySelector(".namecard");
  if (!card || !("IntersectionObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  // Already on screen, or already scrolled past: leave it to the stylesheet
  if (card.getBoundingClientRect().top < window.innerHeight) return;

  card.dataset.tape = "waiting";
  var watcher = new IntersectionObserver(function (entries) {
    if (!entries[0].isIntersecting) return;
    card.dataset.tape = "on";
    watcher.disconnect();
  }, { threshold: 0.35 });
  watcher.observe(card);
})();

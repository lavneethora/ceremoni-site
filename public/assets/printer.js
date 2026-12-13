// The name card printer in the hero. The page already holds the finished card,
// so with no script, or with reduced motion, that is what shows. This rewinds
// it and plays the printing: the name is typed, the card feeds out, the QR
// code is added and the card is cut.
(function () {
  "use strict";

  var stage = document.querySelector(".ticket__stage");
  if (!stage || !window.requestAnimationFrame || !("IntersectionObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  function part(name) {
    return stage.querySelector('[data-part="' + name + '"]');
  }

  var typed = part("typed"), cursor = part("cursor"), light = part("light"), feed = part("feed"),
    reveal = part("reveal"), cut = part("cut"), status = part("status");
  var name = typed.textContent;
  var qrHeight = Number(reveal.getAttribute("height"));
  var end = 4100;
  var frame = 0;

  function progress(time, start, span) {
    return Math.max(0, Math.min(1, (time - start) / span));
  }

  function ease(n) {
    return 1 - Math.pow(1 - n, 3);
  }

  function draw(time) {
    var slide = progress(time, 3400, 260);
    typed.textContent = name.slice(0, Math.floor(name.length * progress(time, 0, 1100)));
    cursor.setAttribute("opacity", time < 1200 ? "1" : "0");
    light.setAttribute("class", time >= 1100 ? "tk-accent" : "tk-sheet");
    var y = -228 * (1 - progress(time, 1300, 1400)) + 19 * ease(progress(time, 3660, 330));
    feed.setAttribute("transform", "translate(0 " + y.toFixed(1) + ")");
    reveal.setAttribute("height", String(qrHeight * progress(time, 2750, 500)));
    cut.setAttribute("transform", "translate(" + (122 + slide * 298).toFixed(1) + " 0)");
    cut.setAttribute("opacity", slide > 0 && slide < 1 ? "1" : "0");
    status.textContent = time < 1100 ? "TYPING" : time < 2750 ? "PRINTING" :
      time < 3400 ? "ADDING QR" : time < 4000 ? "CUTTING" : "CARD READY";
  }

  function play() {
    var began = null;
    window.cancelAnimationFrame(frame);
    function tick(now) {
      if (began === null) began = now;
      var time = Math.min(end, now - began);
      draw(time);
      if (time < end) frame = window.requestAnimationFrame(tick);
    }
    draw(0);
    frame = window.requestAnimationFrame(tick);
  }

  var again = document.createElement("button");
  again.type = "button";
  again.className = "ticket__again";
  again.textContent = "Print again";
  again.addEventListener("click", play);
  stage.parentNode.appendChild(again);

  draw(0);
  var watcher = new IntersectionObserver(function (entries) {
    if (!entries[0].isIntersecting) return;
    watcher.disconnect();
    play();
  }, { threshold: 0.35 });
  watcher.observe(stage);
})();

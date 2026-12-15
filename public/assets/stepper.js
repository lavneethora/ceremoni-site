// The "How it works" stepper. The page holds the three stages as a plain list,
// so with no script or with reduced motion that is what shows. Otherwise one
// stage is shown at a time, going round in a loop: a pill moves along a track
// and the stage under it shows as grain. A number picks a stage and the loop
// carries on from there. The button beside the track pauses the loop, and
// keyboard focus on a number holds it.
//
// Track mechanics adapted from the Process stepper by Andrii Boichuk.
// Copyright (c) 2026 Andrii Boichuk. MIT License, see stepper-licence.txt.
// Ref ab-fbf82ebd. The drawings are Ceremoni's own.
(function () {
  "use strict";

  var section = document.querySelector("#how");
  if (!section || !window.requestAnimationFrame || !("IntersectionObserver" in window) || !("ResizeObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  var PAD = 8, HALF = 18, DOT = 24, NECK = 56, MIDDLE = 26, DWELL = 3500;
  var stages = [].slice.call(section.querySelectorAll(".stage"));
  var list = section.querySelector(".workflow");
  var count = stages.length;
  if (count < 2 || !list) return;
  var names = stages.map(function (stage) { return stage.querySelector("h3").textContent; });

  var track = document.createElement("div");
  track.className = "steps";
  track.innerHTML =
    '<svg class="steps__ticks" aria-hidden="true"></svg>' +
    '<svg class="steps__filter" width="0" height="0" aria-hidden="true"><filter id="steps-goo" x="-5%" y="-60%" width="110%" height="220%" color-interpolation-filters="sRGB">' +
    '<feGaussianBlur stdDeviation="5"/><feColorMatrix values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 30 -13"/></filter></svg>' +
    '<div class="steps__goo" aria-hidden="true">' +
    names.map(function () { return '<span class="steps__past"></span>'; }).join("") +
    '<span class="steps__neck"></span><span class="steps__blob"></span></div>' +
    names.map(function (name, i) {
      return '<button type="button" class="steps__dot">' + (i + 1) + "</button>";
    }).join("") +
    '<span class="steps__pill" aria-hidden="true"><span class="steps__num"></span><span class="steps__name"></span></span>';

  function one(name) { return track.querySelector(name); }
  function all(name) { return [].slice.call(track.querySelectorAll(name)); }

  var ticksBox = one(".steps__ticks"), goo = one(".steps__goo"), blob = one(".steps__blob"),
    neck = one(".steps__neck"), pill = one(".steps__pill"), num = one(".steps__num"),
    label = one(".steps__name"), past = all(".steps__past"), dots = all(".steps__dot");

  dots.forEach(function (dot, i) { dot.setAttribute("aria-label", "Step " + (i + 1) + ": " + names[i]); });
  var row = document.createElement("div"), pause = document.createElement("button");
  row.className = "steps-row";
  pause.type = "button";
  pause.className = "steps__pause";
  pause.setAttribute("aria-label", "Pause the steps");
  row.appendChild(track);
  row.appendChild(pause);
  section.classList.add("is-stepper");
  list.parentNode.insertBefore(row, list);
  goo.style.filter = "url(#steps-goo)";

  var width = 0, at = [], nameWidths = [], ticks = [];
  var smooth = 0, lag = 0, over = 0, current = 0, last = 0, frame = 0;
  var timer = 0, onScreen = false, focused = false, paused = false;

  function clamp(n, low, high) { return Math.max(low, Math.min(high, n)); }

  function xAt(step) {
    var i = clamp(Math.floor(step), 0, count - 2);
    return at[i] + (at[i + 1] - at[i]) * (step - i);
  }

  function move(element, x) {
    element.style.transform = "translate3d(" + x.toFixed(2) + "px,0,0)";
  }


  // ---- Grain ----
  // Every drawing is rebuilt from thousands of specks: along its lines, inside
  // its filled shapes and across its lettering. The drawing itself stays in the
  // page as the text for screen readers, and as the picture for visitors without
  // script.
  var CREAM = ["#1C1C18", "#1C1C18", "#282822", "#282822", "#282822", "#35352D", "#4A4A3F", "#645F52"];
  var WARM = ["#B74D32", "#C95F43", "#A5432A", "#D26F54"];
  var TONES = CREAM.concat(WARM);
  var ACCENT = "rgb(183, 77, 50)", PAPER = "rgb(255, 254, 250)";
  var qr = new Image();
  var grains = [];

  function between(low, high) { return low + Math.random() * (high - low); }

  // Where the specks go, in pixels of a picture `size` pixels wide
  function specks(svg, size) {
    var box = svg.viewBox.baseVal, scale = size / box.width, gap = size < 420 ? 0.8 : 0.55;
    var xs = [], ys = [], hot = [], fine = [];

    function add(x, y, warm, small) { xs.push(x * scale); ys.push(y * scale); hot.push(warm); fine.push(small ? 1 : 0); }

    [].forEach.call(svg.querySelectorAll("path, circle"), function (el) {
      if (el.closest("defs") || el.classList.contains("gd")) return;
      var style = window.getComputedStyle(el), warm = style.stroke === ACCENT || style.fill === ACCENT ? 1 : 0;
      var width = parseFloat(style.strokeWidth);
      if (style.stroke !== "none" && width > 0) {
        var total = el.getTotalLength(), spread = width * 0.33;
        for (var along = 0; along < total; along += gap) {
          var point = el.getPointAtLength(along);
          for (var k = 0; k < 3; k++) add(point.x + between(-spread, spread), point.y + between(-spread, spread), warm);
        }
      }
      if (style.fill !== "none" && style.fill !== PAPER) {
        var bounds = el.getBBox(), spot = new DOMPoint(0, 0), pitch = gap * 1.1;
        for (var y = bounds.y; y < bounds.y + bounds.height; y += pitch) {
          for (var x = bounds.x; x < bounds.x + bounds.width; x += pitch) {
            spot.x = x + between(-pitch / 2, pitch / 2);
            spot.y = y + between(-pitch / 2, pitch / 2);
            if (el.isPointInFill(spot)) add(spot.x, spot.y, warm);
          }
        }
      }
    });

    // Lettering and the small QR codes are drawn once, then read off pixel by pixel
    var sharp = 2, layer = document.createElement("canvas");
    layer.width = Math.round(size * sharp);
    layer.height = Math.round(box.height * scale * sharp);
    var paper = layer.getContext("2d", { willReadFrequently: true });
    paper.fillStyle = "#000";
    [].forEach.call(svg.querySelectorAll("text"), function (el) {
      if (Number(el.getAttribute("y")) < 30) return; // the captions along the top stay out of the grain
      var style = window.getComputedStyle(el), middle = el.getAttribute("text-anchor") === "middle";
      paper.font = style.fontStyle + " " + style.fontWeight + " " + (parseFloat(style.fontSize) * scale * sharp).toFixed(1) + "px " + style.fontFamily;
      paper.textAlign = middle ? "center" : "left";
      if ("letterSpacing" in paper) paper.letterSpacing = (parseFloat(style.letterSpacing) || 0) * scale * sharp + "px";
      paper.fillText(el.textContent, Number(el.getAttribute("x")) * scale * sharp, Number(el.getAttribute("y")) * scale * sharp);
    });
    [].forEach.call(svg.querySelectorAll("image"), function (el) {
      paper.drawImage(qr, Number(el.getAttribute("x")) * scale * sharp, Number(el.getAttribute("y")) * scale * sharp,
        Number(el.getAttribute("width")) * scale * sharp, Number(el.getAttribute("height")) * scale * sharp);
    });
    var pixels = paper.getImageData(0, 0, layer.width, layer.height).data;
    for (var py = 0; py < layer.height; py++) {
      for (var px = 0; px < layer.width; px++) {
        if (pixels[(py * layer.width + px) * 4 + 3] > 110 && Math.random() < 0.8) add((px + Math.random()) / (scale * sharp), (py + Math.random()) / (scale * sharp), 0, true);
      }
    }
    return { xs: xs, ys: ys, hot: hot, fine: fine };
  }

  function makeGrain(stage) {
    var canvas = document.createElement("canvas");
    canvas.className = "grain";
    canvas.setAttribute("aria-hidden", "true");
    stage.appendChild(canvas);
    var g = { stage: stage, canvas: canvas, size: 0 };

    // Built again if the picture has changed size
    g.fit = function () {
      var size = Math.round(canvas.getBoundingClientRect().width);
      if (!size || Math.abs(size - g.size) < 2) return false;
      var ratio = window.devicePixelRatio || 1, found = specks(stage.querySelector(".art"), size), n = found.xs.length;
      g.size = size;
      canvas.width = Math.round(size * ratio);
      canvas.height = Math.round(size * 0.75 * ratio);
      g.ctx = canvas.getContext("2d");
      g.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.x = found.xs;
      g.y = found.ys;
      g.size2 = new Float32Array(n);
      g.buckets = TONES.map(function () { return []; });
      var base = size < 420 ? 0.85 : 1.05;
      for (var i = 0; i < n; i++) {
        g.size2[i] = base * between(0.85, 1.25) * (found.fine[i] ? 0.62 : 1);
        g.buckets[found.hot[i] ? CREAM.length + Math.floor(Math.random() * WARM.length) : Math.floor(Math.random() * CREAM.length)].push(i);
      }
      return true;
    };
    return g;
  }

  function paintGrain(g) {
    g.ctx.clearRect(0, 0, g.size, g.size);
    g.buckets.forEach(function (bucket, tone) {
      g.ctx.fillStyle = TONES[tone];
      g.ctx.beginPath();
      for (var k = 0; k < bucket.length; k++) {
        var i = bucket[k];
        g.ctx.rect(g.x[i], g.y[i], g.size2[i], g.size2[i]);
      }
      g.ctx.fill();
    });
  }

  function showGrain(i) {
    var g = grains[i];
    if (!g) return;
    g.fit();
    paintGrain(g);
  }

  function startGrain() {
    grains = stages.map(makeGrain);
    grains[current].fit();
    section.classList.add("is-grain");
    showGrain(current);
  }

  function select(i) {
    current = i;
    showGrain(i);
    num.textContent = String(i + 1);
    label.textContent = names[i];
    pill.classList.remove("is-new");
    void pill.offsetWidth;
    pill.classList.add("is-new");
    stages.forEach(function (stage, n) { stage.classList.toggle("is-on", n === i); });
    dots.forEach(function (dot, n) {
      if (n === i) dot.setAttribute("aria-current", "step");
      else dot.removeAttribute("aria-current");
    });
  }

  function draw(now, jump) {
    frame = 0;
    if (!width) return;
    var passed = last && !jump ? Math.min(64, now - last) : 16.7;
    last = now;
    function toward(from, to, time) { return jump ? to : from + (to - from) * (1 - Math.exp(-passed / time)); }

    smooth = toward(smooth, current, 170);
    lag = toward(lag, current, 330);

    var x = xAt(smooth), back = xAt(lag), size = nameWidths[current] + 48;
    // Near the right end the pill grows to the left of its number instead
    var wantOver = x - HALF + size > width - PAD ? 1 : 0;
    over = toward(over, wantOver, 140);
    var shift = over * (size - HALF * 2);
    var left = clamp(x - HALF - shift, PAD, width - PAD - size);
    var tail = clamp(back - HALF - shift, PAD, width - PAD - size);
    pill.style.width = size.toFixed(2) + "px";
    move(pill, left);
    move(num, x - DOT / 2 - left);
    move(label, wantOver ? 12 : 36);

    var from = Math.min(left, tail), span = Math.abs(left - tail) + size;
    blob.style.width = span.toFixed(2) + "px";
    move(blob, from);

    // A thread of ink from the last number behind the pill, thinning as it leaves
    var start = 0, gap = Infinity;
    for (var i = count - 1; i >= 0; i--) {
      if (at[i] + DOT / 2 > from) continue;
      start = at[i];
      gap = from - (at[i] + DOT / 2);
      break;
    }
    var thick = gap > 0 && gap < NECK ? DOT * 0.62 * (1 - gap / NECK) : 0;
    neck.style.height = (thick < 3 ? 0 : thick).toFixed(2) + "px";
    neck.style.width = thick ? (from + HALF - start).toFixed(2) + "px" : "0px";
    move(neck, start);

    var reach = Math.max(x, back) + 0.5;
    dots.forEach(function (dot, n) {
      dot.classList.toggle("is-past", at[n] <= reach);
      dot.classList.toggle("is-covered", at[n] + 10 > from && at[n] - 10 < from + span);
      past[n].classList.toggle("is-past", at[n] <= reach);
    });
    // Ticks stand taller the nearer they are to the pill
    ticks.forEach(function (tick) {
      var away = Math.max(0, from - tick.x, tick.x - (from + span));
      var near = clamp(1 - away / 90, 0, 1);
      var tall = 14 + 20 * near * near * (3 - 2 * near);
      tick.line.setAttribute("y1", (MIDDLE + tall / 2).toFixed(1));
      tick.line.setAttribute("y2", (MIDDLE - tall / 2).toFixed(1));
      tick.line.classList.toggle("is-past", tick.x <= reach);
    });

    if (Math.abs(current - smooth) > 0.002 || Math.abs(current - lag) > 0.002 || Math.abs(wantOver - over) > 0.01) ask();
    else last = 0;
  }

  function ask() {
    if (!frame) frame = window.requestAnimationFrame(function (now) { draw(now, false); });
  }

  function measure() {
    width = track.clientWidth;
    if (!width) return;
    nameWidths = names.map(function (name) {
      label.textContent = name;
      return Math.ceil(label.getBoundingClientRect().width);
    });
    label.textContent = names[current];
    at = names.map(function (name, i) { return PAD + HALF + (width - (PAD + HALF) * 2) * i / (count - 1); });
    dots.forEach(function (dot, i) {
      dot.style.left = at[i] + "px";
      past[i].style.left = at[i] + "px";
    });

    var places = [];
    for (var gap = 0; gap < count - 1; gap++) {
      var length = at[gap + 1] - at[gap], steps = Math.max(4, Math.round(length / 12));
      for (var j = 1; j < steps; j++) places.push(at[gap] + length * j / steps);
    }
    places = places.filter(function (x) {
      return at.every(function (dot) { return Math.abs(x - dot) >= DOT / 2 + 4; });
    });
    ticksBox.innerHTML = places.map(function (x) {
      return '<line x1="' + x.toFixed(1) + '" x2="' + x.toFixed(1) + '" y1="' + (MIDDLE + 7) + '" y2="' + (MIDDLE - 7) + '"/>';
    }).join("");
    ticks = [].slice.call(ticksBox.querySelectorAll("line")).map(function (line, i) {
      return { line: line, x: places[i] };
    });
    draw(window.performance.now(), true);
    if (grains.length && grains[current].fit()) paintGrain(grains[current]);
  }

  // The loop runs only while the card is on screen
  function wait() {
    window.clearTimeout(timer);
    if (!onScreen || focused || paused || document.hidden) return;
    timer = window.setTimeout(function () { go((current + 1) % count); }, DWELL);
  }

  function go(i) {
    select(i);
    ask();
    wait();
  }

  dots.forEach(function (dot, i) {
    dot.addEventListener("click", function () { go(i); });
  });
  track.addEventListener("focusin", function (event) { focused = event.target.matches(":focus-visible"); wait(); });
  track.addEventListener("focusout", function () { focused = false; wait(); });
  document.addEventListener("visibilitychange", wait);
  pause.addEventListener("click", function () {
    paused = !paused;
    pause.classList.toggle("is-paused", paused);
    pause.setAttribute("aria-label", paused ? "Play the steps" : "Pause the steps");
    wait();
  });

  new ResizeObserver(function () { if (track.clientWidth !== width) measure(); }).observe(track);
  select(0);
  measure();
  if (document.fonts) document.fonts.ready.then(measure);
  qr.onload = function () { (document.fonts ? document.fonts.ready : Promise.resolve()).then(startGrain); };
  qr.src = "/assets/img/qr.svg";

  // The loop runs only while the card is on screen
  new IntersectionObserver(function (entries) {
    onScreen = entries[0].isIntersecting;
    wait();
  }, { threshold: 0.3 }).observe(list);
})();

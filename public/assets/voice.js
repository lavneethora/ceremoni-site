// "A name becomes a voice", above the audio samples. "ceremoni" is drawn in
// thousands of grains. While a clip plays they spread into the sound of it,
// shaped by the same loudness numbers the players use, then gather back into
// the word. Each grain has its own momentum, so a moving pointer stirs them
// like a liquid.
(function () {
  "use strict";

  var canvas = document.querySelector(".voice");
  if (!canvas || !canvas.getContext || !window.requestAnimationFrame) return;
  var ctx = canvas.getContext("2d");
  var audios = Array.prototype.slice.call(document.querySelectorAll("#hear audio[data-peaks]"));
  if (!ctx || !audios.length) return;

  function read(audio) {
    return audio.dataset.peaks.split(",").map(function (n) { return Number(n) / 100; });
  }

  var WORD = "ceremoni";
  var TONES = ["#F8F6EF", "#CDBFA3", "#A9977A", "#D5694D"]; // the last is the accent
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var rest = read(audios[audios.length - 1]); // the announcement, when nothing plays
  var shape = rest.slice();
  var width = 0, height = 0;
  var frame = 0, visible = false, clock = 0, idle = 0, last = 0, spread = 0;
  // The pointer is followed with a little lag, which is what makes a stroke smooth
  var pointer = { x: 0, y: 0, tx: 0, ty: 0, vx: 0, vy: 0, on: false };
  var dots = [];
  // Share of the grains drawn. It comes down on a machine that cannot keep up
  var share = 1, slow = 0;

  canvas.hidden = false;

  // Lay the word out off screen and keep a dot wherever there is ink
  function sample() {
    var page = document.createElement("canvas");
    var pen = page.getContext("2d");
    page.width = width;
    page.height = height;
    var type = Math.min(width * 0.26, height * 0.9);
    pen.font = Math.round(type) + "px 'Instrument Serif Web', Georgia, serif";
    pen.textAlign = "center";
    pen.textBaseline = "alphabetic";
    // Centre the bodies of the letters. None of them hang below the line
    var box = pen.measureText("ceremon");
    var line = height / 2 + (box.actualBoundingBoxAscent || type * 0.45) / 2;
    pen.fillText(WORD, width / 2, line, width * 0.94);
    var ink = pen.getImageData(0, 0, width, height).data;
    var spots = [];
    var x, y, i;
    for (y = 0; y < height; y++) {
      for (x = 0; x < width; x++) {
        if (ink[(y * width + x) * 4 + 3] > 128) spots.push(x, y);
      }
    }
    var count = width < 600 ? 9000 : 30000;
    var grain = width < 600 ? 0.9 : 1.15;
    dots = [];
    for (i = 0; i < count && spots.length; i++) {
      var at = 2 * Math.floor(Math.random() * (spots.length / 2));
      // A few stray grains around the edges, so the letters look poured
      var stray = Math.random() < 0.05 ? 9 : 1.2;
      var pick = Math.random();
      dots.push({ x: spots[at] + (Math.random() - 0.5) * stray, y: spots[at + 1] + (Math.random() - 0.5) * stray,
        side: Math.random() * 2 - 1, seed: Math.random() * 6.283, lag: Math.random() * 0.3, keep: Math.random(),
        size: grain * (0.7 + Math.random() * (Math.random() < 0.03 ? 2 : 0.8)), tone: pick < 0.55 ? 0 : pick < 0.83 ? 1 : 2,
        ox: 0, oy: 0, vx: 0, vy: 0 });
    }
    // Left to right in the word is start to end in the clip
    dots.sort(function (a, b) { return a.x - b.x; });
    dots.forEach(function (dot, i) { dot.u = i / Math.max(1, dots.length - 1); });
  }

  function size() {
    var ratio = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.round(canvas.clientWidth), h = Math.round(canvas.clientHeight);
    if (!w || !h) return;
    width = w;
    height = h;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    sample();
    step(1);
  }

  function loudness(u) {
    var at = Math.max(0, Math.min(0.999, u)) * (shape.length - 1), i = Math.floor(at), t = at - i;
    return shape[i] * (1 - t) + shape[Math.min(shape.length - 1, i + 1)] * t;
  }

  function playing() {
    for (var i = 0; i < audios.length; i++) if (!audios[i].paused) return audios[i];
    return null;
  }

  function smooth(v) {
    v = Math.max(0, Math.min(1, v));
    return v * v * (3 - 2 * v);
  }

  // Move every dot on by `frames` sixtieths of a second, then paint them
  function step(frames) {
    var audio = playing();
    var length = audio ? audio.duration || Number(audio.dataset.duration) : 0;
    var now = audio && length ? audio.currentTime / length : -1;

    var follow = 1 - Math.pow(0.75, frames);
    var px = pointer.x, py = pointer.y;
    pointer.x += (pointer.tx - pointer.x) * follow;
    pointer.y += (pointer.ty - pointer.y) * follow;
    pointer.vx = (pointer.x - px) / frames;
    pointer.vy = (pointer.y - py) / frames;
    var speed = Math.min(40, Math.sqrt(pointer.vx * pointer.vx + pointer.vy * pointer.vy));
    var reach = width < 600 ? 80 : 130;
    var drag = Math.pow(0.93, frames);
    var streaks = [[], [], [], []];
    var grains = [[], [], [], []];
    var i;

    ctx.clearRect(0, 0, width, height);
    for (i = 0; i < dots.length; i++) {
      var dot = dots[i];
      if (dot.keep > share) continue;
      var m = smooth(spread * 1.3 - dot.lag);
      var near = now >= 0 ? Math.exp(-Math.pow((dot.u - now) * 11, 2)) : 0;
      var tall = height * 0.42 * loudness(dot.u) * (1 + near * 0.5);
      var waveX = width * 0.02 + dot.u * width * 0.96;
      var waveY = height / 2 + dot.side * tall * (0.78 + 0.22 * Math.sin(clock * 5 + dot.seed + dot.u * 16));
      // Where it belongs, breathing a little
      var homeX = dot.x + (waveX - dot.x) * m + (still ? 0 : Math.sin(clock * 0.9 + dot.y * 0.04 + dot.seed * 0.3) * 1.1);
      var homeY = dot.y + (waveY - dot.y) * m + (still ? 0 : Math.cos(clock * 0.7 + dot.x * 0.022) * 1.6);

      if (!still) {
        if (pointer.on && speed > 0.2) {
          var dx = homeX + dot.ox - pointer.x, dy = homeY + dot.oy - pointer.y;
          var far = Math.sqrt(dx * dx + dy * dy) || 1;
          if (far < reach) {
            // Only movement stirs: carried along the stroke and curled round it
            var f = (1 - far / reach) * (1 - far / reach) * frames;
            var turn = (dot.seed > 3.14 ? 1 : 0.55) * speed * 0.09;
            dot.vx += (pointer.vx * 0.17 - (dy / far) * turn) * f;
            dot.vy += (pointer.vy * 0.17 + (dx / far) * turn) * f;
          }
        }
        // Stirred dots wander in slow eddies on their way home
        var stirred = Math.min(1, (Math.abs(dot.ox) + Math.abs(dot.oy)) / 50);
        if (stirred > 0.01) {
          dot.vx += Math.sin((homeY + dot.oy) * 0.045 + clock * 2.1 + dot.seed * 0.2) * stirred * 0.22 * frames;
          dot.vy += Math.cos((homeX + dot.ox) * 0.045 - clock * 1.7) * stirred * 0.22 * frames;
        }
        // A soft spring back, weaker for some so they trail behind
        var pull = 0.006 + dot.lag * 0.02;
        dot.vx = (dot.vx - dot.ox * pull * frames) * drag;
        dot.vy = (dot.vy - dot.oy * pull * frames) * drag;
        dot.ox += dot.vx * frames;
        dot.oy += dot.vy * frames;
      }

      var x = homeX + dot.ox, y = homeY + dot.oy;
      var lit = near > 0.3 || (m > 0.4 && Math.abs(dot.side) < 0.25);
      var tone = lit ? 3 : dot.tone;
      if (dot.vx * dot.vx + dot.vy * dot.vy > 2.5) {
        streaks[tone].push(x - dot.vx * 2.6, y - dot.vy * 2.6, x, y);
      } else {
        grains[tone].push(x, y, dot.size * (1 + near * 0.6));
      }
    }
    // One fill for each tone: thirty thousand separate ones would crawl
    ctx.globalAlpha = 0.86 - spread * 0.14;
    grains.forEach(function (list, tone) {
      if (!list.length) return;
      ctx.fillStyle = TONES[tone];
      ctx.beginPath();
      for (var k = 0; k < list.length; k += 3) {
        var side = list[k + 2];
        ctx.rect(list[k] - side / 2, list[k + 1] - side / 2, side, side);
      }
      ctx.fill();
    });
    // Fast dots are drawn as short streaks, all of one tone in one go
    ctx.lineWidth = 1;
    ctx.lineCap = "round";
    ctx.globalAlpha = 0.65;
    streaks.forEach(function (lines, tone) {
      if (!lines.length) return;
      ctx.strokeStyle = TONES[tone];
      ctx.beginPath();
      for (var k = 0; k < lines.length; k += 4) {
        ctx.moveTo(lines[k], lines[k + 1]);
        ctx.lineTo(lines[k + 2], lines[k + 3]);
      }
      ctx.stroke();
    });
    ctx.globalAlpha = 1;
  }

  function tick(time) {
    var passed = last ? Math.min(time - last, 50) : 16;
    last = time;
    // A run of slow frames means too many grains for this machine
    slow = passed > 24 ? slow + 1 : Math.max(0, slow - 1);
    if (slow > 30 && share > 0.3) {
      share *= 0.75;
      slow = 0;
    }
    var audio = playing();
    // Ease towards the shape of whatever is playing
    var target = audio ? read(audio) : rest;
    for (var i = 0; i < shape.length; i++) shape[i] += (target[i] - shape[i]) * 0.1;
    clock += passed / 1000;
    idle += passed / 1000;
    // Sound while a clip plays. Otherwise the word, loosening every few seconds
    var turn = (idle % 9) / 9;
    var loose = smooth((turn - 0.55) / 0.15) * (1 - smooth((turn - 0.84) / 0.15));
    spread += ((audio ? 1 : pointer.on ? 0 : loose) - spread) * 0.07;
    step(passed / 16.67);
    frame = window.requestAnimationFrame(tick);
  }

  // Only runs while it can be seen
  function run() {
    window.cancelAnimationFrame(frame);
    last = 0;
    if (visible && !document.hidden && !still) frame = window.requestAnimationFrame(tick);
  }

  function move(event) {
    var box = canvas.getBoundingClientRect();
    pointer.tx = event.clientX - box.left;
    pointer.ty = event.clientY - box.top;
    if (!pointer.on) {
      // No stroke from wherever the pointer was last seen
      pointer.x = pointer.tx;
      pointer.y = pointer.ty;
      pointer.on = true;
    }
  }

  function leave() {
    pointer.on = false;
    idle = 0;
  }

  // When a clip stops, the sound gathers back into the word
  audios.forEach(function (audio) {
    audio.addEventListener("pause", function () { idle = 0; });
  });
  canvas.addEventListener("pointermove", move);
  canvas.addEventListener("pointerdown", move);
  canvas.addEventListener("pointerleave", leave);
  canvas.addEventListener("pointercancel", leave);
  document.addEventListener("visibilitychange", run);
  window.addEventListener("resize", size);

  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      // Each visit starts on the word
      if (entries[0].isIntersecting && !visible) idle = 0;
      visible = entries[0].isIntersecting;
      run();
    }).observe(canvas);
  } else {
    visible = true;
    run();
  }
  size();
  // A canvas does not ask for a font by itself
  if (document.fonts && document.fonts.load) document.fonts.load("100px 'Instrument Serif Web'").then(size, size);
})();

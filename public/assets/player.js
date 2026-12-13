// Custom players for the audio samples. The pages ship plain <audio controls>,
// so if this file never runs the browser's own player is still there.
(function () {
  "use strict";

  var players = [];

  function clock(seconds) {
    var whole = Math.max(0, Math.floor(seconds));
    return Math.floor(whole / 60) + ":" + String(whole % 60).padStart(2, "0");
  }

  function make(tag, className) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    return el;
  }

  function build(clip) {
    var audio = clip.querySelector("audio");
    var caption = clip.querySelector("figcaption");
    if (!audio || !audio.dataset.peaks) return;
    var name = (caption ? caption.textContent : "sample").trim().toLowerCase();

    var player = make("div", "player");
    var button = make("button", "player__button");
    var track = make("div", "player__track");
    var seek = make("input", "player__seek");
    var wave = make("div", "player__wave");
    var time = make("span", "player__time");

    button.type = "button";
    seek.type = "range";
    seek.min = "0";
    seek.max = "1";
    seek.step = "0.1";
    seek.value = "0";
    seek.setAttribute("aria-label", "Seek " + name);
    wave.setAttribute("aria-hidden", "true");

    var bars = audio.dataset.peaks.split(",").map(function (peak) {
      var bar = make("span");
      bar.style.height = peak + "%";
      wave.appendChild(bar);
      return bar;
    });

    var frame = 0;

    // iPhones often wait for a tap before reading the file, so the page
    // carries the length too
    function total() {
      return isFinite(audio.duration) ? audio.duration : Number(audio.dataset.duration) || 0;
    }

    function draw() {
      var length = total();
      var at = audio.currentTime;
      var played = length ? (at / length) * bars.length : 0;
      bars.forEach(function (bar, i) {
        bar.classList.toggle("is-played", i < played);
      });
      // Whole seconds for reading, and a short clip is never shown as 0:00
      var whole = length ? clock(Math.max(1, Math.round(length))) : "0:00";
      time.textContent = clock(at) + " / " + whole;
      if (length) seek.max = String(length);
      seek.value = String(at);
      seek.setAttribute("aria-valuetext", clock(at) + " of " + whole);
    }

    function tick() {
      draw();
      frame = window.requestAnimationFrame(tick);
    }

    function state(playing) {
      player.classList.toggle("is-playing", playing);
      button.setAttribute("aria-label", (playing ? "Pause " : "Play ") + name);
      window.cancelAnimationFrame(frame);
      if (playing) tick();
      else draw();
    }

    button.addEventListener("click", function () {
      if (!audio.paused) {
        audio.pause();
        return;
      }
      var started = audio.play();
      if (started) started.catch(function () { state(false); });
    });

    seek.addEventListener("input", function () {
      if (total()) audio.currentTime = Number(seek.value);
      draw();
    });

    audio.addEventListener("play", function () {
      players.forEach(function (other) {
        if (other !== audio) other.pause();
      });
      state(true);
    });
    audio.addEventListener("pause", function () { state(false); });
    audio.addEventListener("ended", function () {
      audio.currentTime = 0;
      state(false);
    });
    audio.addEventListener("loadedmetadata", draw);
    audio.addEventListener("durationchange", draw);
    audio.addEventListener("seeked", draw);

    track.appendChild(seek);
    track.appendChild(wave);
    player.appendChild(button);
    player.appendChild(track);
    player.appendChild(time);
    audio.controls = false;
    audio.parentNode.insertBefore(player, audio);
    players.push(audio);

    // A file that will not load gets the browser's own player back
    audio.addEventListener("error", function () {
      audio.controls = true;
      player.remove();
    });

    state(false);
  }

  document.querySelectorAll(".take__clip").forEach(build);
})();

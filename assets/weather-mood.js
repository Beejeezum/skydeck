/* Optional, locally served licensed ambience. No third-party runtime requests. */
(function (window, document) {
  'use strict';
  if (window.SkyDeckWeatherMood) return;
  var scriptUrl = document.currentScript && document.currentScript.src;
  var assetBase = new URL('.', scriptUrl || new URL('assets/weather-mood.js', window.location.href));
  var MODES = ['soft', 'muted', 'off'];
  var STORAGE_KEY = 'skydeck.weatherMood.mode.v1';
  var VOLUME = 0.08;
  var mode = 'soft', gestureSeen = false, active = false, desiredMood = 'fair';
  var manifestPromise = null, manifest = null, layer = null, video = null, credit = null;
  var loadedMood = null, pendingMood = null, generation = 0, playing = false, playPending = false, audioBlocked = false;
  var loadTimer = null, failedMoods = Object.create(null);
  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  try { var saved = window.localStorage.getItem(STORAGE_KEY); if (MODES.indexOf(saved) !== -1) mode = saved; } catch (_) {}

  function eligible() { return active && mode !== 'off' && !reducedMotion.matches && !document.hidden; }
  function clearTimer() { if (loadTimer !== null) window.clearTimeout(loadTimer); loadTimer = null; }
  function conceal() {
    playing = false;
    document.body.classList.remove('weather-mood-playing');
    if (layer) layer.classList.remove('is-playing');
    if (credit) credit.hidden = true;
  }
  function pause(release) {
    clearTimer();
    playPending = false;
    conceal();
    if (video) {
      video.muted = true;
      try { video.pause(); } catch (_) {}
      if (release) {
        video.removeAttribute('src');
        try { video.load(); } catch (_) {}
        loadedMood = null;
      }
    }
    if (layer) layer.hidden = true;
  }
  function fail(mood) {
    failedMoods[mood] = true; generation += 1; pendingMood = null;
    pause(true);
  }
  function applyAudio() {
    if (!video) return;
    video.volume = VOLUME;
    video.muted = !(mode === 'soft' && gestureSeen && !audioBlocked && eligible());
  }
  function installDom() {
    if (video) return;
    if (!document.getElementById('sky-deck-weather-mood-style')) {
      var style = document.createElement('link');
      style.id = 'sky-deck-weather-mood-style'; style.rel = 'stylesheet';
      style.href = new URL('weather-mood.css', assetBase).href;
      document.head.appendChild(style);
    }
    var host = document.getElementById('deck') || document.body;
    layer = document.createElement('div'); layer.className = 'weather-mood-layer';
    layer.id = 'sky-deck-weather-mood'; layer.hidden = true; layer.setAttribute('aria-hidden', 'true');
    video = document.createElement('video');
    video.loop = true; video.muted = true; video.defaultMuted = true;
    video.playsInline = true; video.preload = 'none'; video.volume = VOLUME;
    video.setAttribute('playsinline', ''); video.setAttribute('muted', '');
    video.setAttribute('disablepictureinpicture', ''); video.setAttribute('tabindex', '-1');
    layer.appendChild(video); host.appendChild(layer);
    credit = document.createElement('div'); credit.className = 'weather-mood-credit'; credit.hidden = true;
    credit.id = 'sky-deck-weather-mood-credit'; host.appendChild(credit);
    video.addEventListener('playing', function () {
      if (!eligible() || loadedMood !== desiredMood || failedMoods[desiredMood]) { pause(false); return; }
      playing = true; playPending = false; clearTimer(); layer.hidden = false;
      document.body.classList.add('weather-mood-playing');
      layer.classList.add('is-playing'); credit.hidden = false;
    });
    video.addEventListener('error', function () { if (eligible() && loadedMood) fail(loadedMood); });
  }
  function externalLink(text, url) {
    var link = document.createElement('a'); link.textContent = text; link.href = url;
    link.target = '_blank'; link.rel = 'noopener'; return link;
  }
  function updateCredit(mood) {
    credit.textContent = '';
    credit.appendChild(externalLink(mood.credit + ' · resized / looped reference film', mood.sourceUrl));
    var separator = document.createElement('span'); separator.textContent = ' · '; credit.appendChild(separator);
    credit.appendChild(externalLink(mood.license, mood.licenseUrl));
  }
  function loadManifest() {
    if (manifestPromise) return manifestPromise;
    manifestPromise = window.fetch(new URL('weather-moods.json', assetBase).href, {credentials:'same-origin'})
      .then(function (response) { if (!response.ok) throw new Error('Mood list unavailable'); return response.json(); })
      .then(function (data) {
        ['rain','fair','cloudy'].forEach(function (key) {
          var mood = data.moods && data.moods[key];
          if (!mood || !/^weather-media\/[a-z0-9-]+\.mp4$/.test(mood.file) ||
              !/^https:\/\/commons\.wikimedia\.org\/wiki\/File:/.test(mood.sourceUrl) ||
              !/^https:\/\/creativecommons\.org\//.test(mood.licenseUrl) ||
              typeof mood.credit !== 'string') throw new Error('Invalid mood list');
        });
        manifest = data; return data;
      }).catch(function (error) { manifestPromise = null; throw error; });
    return manifestPromise;
  }
  function startPlayback(token, moodKey) {
    if (token !== generation || !eligible() || playPending) return;
    playPending = true;
    layer.hidden = false; applyAudio();
    var result;
    try { result = video.play(); } catch (_) { fail(moodKey); return; }
    if (result && result.catch) result.catch(function (error) {
      if (token !== generation || !eligible()) return;
      // Browsers can reject audible play after an earlier gamepad gesture.
      // Retry the same local video muted; never alter the system volume.
      if (error && error.name === 'NotAllowedError' && !video.muted) {
        audioBlocked = true;
        video.muted = true;
        var retry;
        try { retry = video.play(); } catch (_) { fail(moodKey); return; }
        if (retry && retry.catch) retry.catch(function () { if (token === generation) fail(moodKey); });
      } else fail(moodKey);
    });
    clearTimer();
    loadTimer = window.setTimeout(function () {
      if (token === generation && eligible() && !playing) fail(moodKey);
    }, 12000);
  }
  function reconcile() {
    if (!eligible()) {
      generation += 1; pendingMood = null;
      pause(mode === 'off' || reducedMotion.matches); return;
    }
    if (failedMoods[desiredMood]) return;
    if (video && loadedMood === desiredMood) {
      applyAudio();
      if (!playing) startPlayback(generation, desiredMood);
      return;
    }
    if (pendingMood === desiredMood) return;
    generation += 1;
    var token = generation, moodKey = desiredMood;
    pause(true); pendingMood = moodKey;
    loadManifest().then(function () {
      if (token !== generation || !eligible()) return;
      installDom(); updateCredit(manifest.moods[moodKey]);
      loadedMood = moodKey; pendingMood = null;
      video.src = new URL(manifest.moods[moodKey].file, assetBase).href;
      video.preload = 'auto';
      startPlayback(token, moodKey);
    }).catch(function () { if (token === generation) fail(moodKey); });
  }
  function chooseMood(weather) {
    weather = weather || {};
    var text = String(weather.shortForecast || weather.summary || weather.description || '').toLowerCase();
    if (/rain|shower|thunder|drizzle|snow|sleet|hail/.test(text)) return 'rain';
    var speeds = String(weather.windSpeed || '').match(/\d+(?:\.\d+)?/g) || [];
    var maxWind = speeds.reduce(function (maximum, value) { return Math.max(maximum, Number(value)); }, 0);
    if (/cloud|overcast|fog|mist|wind|haze/.test(text) || maxWind >= 15 || weather.isDaytime === false) return 'cloudy';
    return 'fair';
  }
  function update(options) {
    options = options || {}; active = options.active === true;
    desiredMood = chooseMood(options.weather); reconcile();
  }
  function setMode(value) {
    if (MODES.indexOf(value) === -1) return mode;
    mode = value;
    try { window.localStorage.setItem(STORAGE_KEY, mode); } catch (_) {}
    reconcile(); return mode;
  }
  function onGesture() {
    gestureSeen = true;
    audioBlocked = false;
    if (!eligible()) return;
    if (failedMoods[desiredMood]) { delete failedMoods[desiredMood]; reconcile(); return; }
    applyAudio();
    if (video && !playing) startPlayback(generation, desiredMood);
  }
  if (reducedMotion.addEventListener) reducedMotion.addEventListener('change', reconcile);
  else if (reducedMotion.addListener) reducedMotion.addListener(reconcile);
  document.addEventListener('visibilitychange', reconcile);
  window.addEventListener('pagehide', function () { active = false; generation += 1; pause(true); });
  window.SkyDeckWeatherMood = Object.freeze({
    update:update,
    setMode:setMode,
    cycleMode:function () { return setMode(MODES[(MODES.indexOf(mode) + 1) % MODES.length]); },
    getMode:function () { return mode; },
    onGesture:onGesture
  });
})(window, document);

/* SkyDeck photo sequencing. ES5 syntax for the temporary Chromium60 display. */
(function (window, document) {
  'use strict';
  var generation = 0, front = null, back = null, currentKey = '', currentSrc = '';
  var pending = null, loader = null, loadTimer = null, photoTween = null, driftTween = null;
  var captions = [], phase = 'idle', requestedPause = false, failedKey = '', failedAt = 0, lastPause = null;
  var media = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  var reduced = !!(media && media.matches);

  function engine() {
    var value = window.gsap;
    return value && typeof value.to === 'function' && typeof value.set === 'function' ? value : null;
  }
  function legacy() {
    return !!(window.SkyDeckLegacyTV && window.SkyDeckLegacyTV.enabled) ||
      !!(document.documentElement.classList && document.documentElement.classList.contains('legacy-tv'));
  }
  function paused() { return requestedPause || document.hidden === true; }
  function now() { return window.performance && typeof window.performance.now === 'function' ? window.performance.now() : (Date.now ? Date.now() : new Date().getTime()); }
  function call(callback, value) { if (typeof callback === 'function') callback(value); }
  function kill(tween) { if (tween && typeof tween.kill === 'function') tween.kill(); }
  function set(element, values) {
    if (!element) return;
    var gsap = engine();
    if (gsap) { gsap.set(element, values); return; }
    if (values.opacity !== undefined) element.style.opacity = String(values.opacity);
    if (values.zIndex !== undefined) element.style.zIndex = String(values.zIndex);
    if (values.scale !== undefined || values.y !== undefined) {
      element.style.transform = 'translateY(' + (values.y || 0) + 'px) scale(' + (values.scale || 1) + ')';
    }
  }
  function usableSource(value) {
    return typeof value === 'string' && value.split(/[/?]/).indexOf('..') < 0 &&
      /^(?:\/?assets\/[A-Za-z0-9_./-]+|\/api\/(?:nasa|clouds)\/image\/[A-Za-z0-9_-]+)(?:\?v=[A-Za-z0-9_.-]+)?$/.test(value);
  }
  function active() {
    if (front && back) return true;
    var a = document.getElementById('photoA'), b = document.getElementById('photoB');
    if (!a || !b || a === b || !a.style || !b.style) return false;
    front = a; back = b;
    if (!a.style.backgroundImage && b.style.backgroundImage) { front = b; back = a; }
    set(front, {opacity: front.style.backgroundImage ? 1 : 0, zIndex: 1});
    set(back, {opacity: 0, zIndex: 0});
    document.documentElement.classList.add('scene-motion-active');
    return true;
  }
  function clearLoader(abort) {
    if (loadTimer !== null) window.clearTimeout(loadTimer);
    loadTimer = null;
    if (loader) {
      loader.onload = loader.onerror = null;
      if (abort !== false && typeof loader.removeAttribute === 'function') loader.removeAttribute('src');
    }
    loader = null;
  }
  function captionRecord(element) {
    var index;
    for (index = 0; index < captions.length; index++) if (captions[index].element === element) return captions[index];
    if (captions.length >= 8) {
      var removed = captions.shift(); kill(removed.tween); set(removed.element, {opacity: 1, y: 0});
    }
    var value = {element: element, key: '', photoKey: '', pending: null, tween: null};
    captions.push(value);
    if (element.classList) element.classList.add('scene-motion-caption');
    return value;
  }
  function hideCaptions() {
    captions.forEach(function (record) {
      kill(record.tween); record.tween = null;
      var gsap = engine();
      if (gsap && !reduced) record.tween = gsap.to(record.element, {opacity: 0, duration: .24,
        ease: 'power1.out', overwrite: true, paused: paused()});
      else set(record.element, {opacity: 0, y: 0});
    });
  }
  function restoreCaptions() {
    captions.forEach(function (record) { kill(record.tween); record.tween = null; record.pending = null; set(record.element, {opacity: 1, y: 0}); });
  }
  function normalize() {
    if (front) set(front, {opacity: currentSrc || front.style.backgroundImage ? 1 : 0, zIndex: 1});
    if (back) { set(back, {opacity: 0, zIndex: 0, scale: 1}); back.style.backgroundImage = ''; }
  }
  function cancelTweens() {
    kill(photoTween); kill(driftTween); photoTween = driftTween = null;
    captions.forEach(function (record) { kill(record.tween); record.tween = null; });
  }
  function startDrift(options) {
    var gsap = engine();
    if (!gsap || legacy() || reduced || options.drift === false) return;
    driftTween = gsap.to(front, {scale: 1.018, duration: 38, ease: 'none', overwrite: true, paused: paused()});
  }
  function flushCaption(record) {
    var options = record.pending;
    if (!options || paused() || phase !== 'idle' || (options.photoKey && options.photoKey !== currentKey)) return;
    record.pending = null;
    if (record.key === options.key && record.photoKey === (options.photoKey || '')) {
      set(record.element, {opacity: 1, y: 0}); return;
    }
    kill(record.tween); record.tween = null;
    call(options.onCommit);
    record.key = options.key; record.photoKey = options.photoKey || '';
    var gsap = engine();
    if (!gsap || reduced) { set(record.element, {opacity: 1, y: 0}); return; }
    set(record.element, {opacity: 0, y: legacy() ? 0 : 8});
    record.tween = gsap.to(record.element, {opacity: 1, y: 0, duration: .95, delay: .16,
      ease: 'power1.out', overwrite: true, paused: paused(), onComplete: function () {
        if (record.key === options.key && record.photoKey === (options.photoKey || '')) record.tween = null;
      }});
  }
  function flushCaptions() { captions.forEach(flushCaption); }
  function revealCaption(options) {
    options = options || {};
    if (!options.element || !options.element.style || typeof options.key !== 'string') return {status: 'unavailable'};
    var record = captionRecord(options.element);
    if (record.key === options.key && record.photoKey === (options.photoKey || '') && !record.pending) {
      return {status: 'current'};
    }
    record.pending = options;
    if (phase !== 'idle' || (options.photoKey && options.photoKey !== currentKey)) set(record.element, {opacity: 0, y: 0});
    flushCaption(record);
    return {status: record.pending ? 'pending' : 'revealing'};
  }
  function commitPhoto(token) {
    if (!pending || pending.token !== token || token !== generation) return;
    var options = pending.options, previous = front;
    set(back, {opacity: 1, zIndex: 2});
    // Keep the lower image fully opaque until the incoming image reaches1.
    front = back; back = previous;
    currentKey = options.key; currentSrc = options.src;
    pending = null; phase = 'idle'; photoTween = null;
    normalize();
    if (front.classList) front.classList.add('visible');
    if (back.classList) back.classList.remove('visible');
    call(options.onCommit, {key: currentKey, src: currentSrc});
    if (options.captionElement) revealCaption({key: 'photo:' + currentKey, photoKey: currentKey, element: options.captionElement});
    flushCaptions(); startDrift(options);
  }
  function beginPhoto(token) {
    if (!pending || pending.token !== token || token !== generation || !pending.ready || paused() || phase === 'blending') return;
    var options = pending.options, gsap = engine();
    phase = 'blending';
    back.style.backgroundImage = 'url("' + options.src + '")';
    back.style.backgroundPosition = options.position || 'center';
    set(front, {opacity: currentSrc || front.style.backgroundImage ? 1 : 0, zIndex: 1});
    set(back, {opacity: 0, zIndex: 2, scale: legacy() || reduced ? 1 : 1.005});
    if (!gsap || reduced || !currentSrc && !front.style.backgroundImage) { commitPhoto(token); return; }
    photoTween = gsap.to(back, {opacity: 1, duration: 2.05,
      delay: Math.max(0, .28 - Math.max(0, now() - pending.startedAt) / 1000),
      ease: 'power1.inOut', overwrite: true, paused: paused(), onComplete: function () { commitPhoto(token); }});
  }
  function failPhoto(token, reason) {
    if (!pending || pending.token !== token || token !== generation) return;
    var options = pending.options;
    failedKey = options.key; failedAt = now();
    clearLoader(); pending = null; phase = 'idle'; normalize(); restoreCaptions();
    call(options.onError, {key: options.key, reason: reason});
  }
  function loadedPhoto(token, image) {
    if (!pending || pending.token !== token || token !== generation) return;
    if (pending.decoding) return;
    pending.decoding = true;
    if (!image.naturalWidth) { failPhoto(token, 'invalid-image'); return; }
    var finish = function () {
      if (!pending || pending.token !== token || token !== generation) return;
      clearLoader(false); pending.image = image; pending.ready = true; phase = 'ready'; beginPhoto(token);
    };
    if (typeof image.decode === 'function') {
      try {
        var promise = image.decode();
        if (promise && typeof promise.then === 'function') {
          promise.then(finish, function () { failPhoto(token, 'decode-failed'); }); return;
        }
      } catch (error) { failPhoto(token, 'decode-failed'); return; }
    }
    finish();
  }
  function requestPhoto(options) {
    options = options || {};
    if (!active() || typeof options.key !== 'string' || !usableSource(options.src)) {
      cancel(); return {status: 'unavailable', key: options.key};
    }
    if (pending && pending.options.key === options.key && pending.options.src === options.src) {
      pending.options = options; return {status: 'pending', key: options.key};
    }
    if (currentSrc === options.src) {
      if (pending) cancel();
      front.style.backgroundPosition = options.position || 'center';
      currentKey = options.key; flushCaptions(); return {status: 'current', key: options.key};
    }
    if (failedKey === options.key && now() - failedAt < 10000) return {status: 'unavailable', key: options.key};
    generation += 1;
    clearLoader(); cancelTweens(); normalize();
    captions.forEach(function (record) {
      if (!record.pending || record.pending.photoKey !== options.key) record.pending = null;
    });
    if (options.captionElement) captionRecord(options.captionElement);
    hideCaptions();
    var token = generation;
    pending = {token: token, options: options, ready: false, startedAt: now()}; phase = 'loading';
    var image = new window.Image(); loader = image;
    image.onload = function () { loadedPhoto(token, image); };
    image.onerror = function () { failPhoto(token, 'load-failed'); };
    loadTimer = window.setTimeout(function () { failPhoto(token, 'load-timeout'); }, 15000);
    image.src = options.src;
    return {status: 'loading', key: options.key};
  }
  function syncPause() {
    var value = paused(), list = [photoTween, driftTween];
    if (value !== lastPause) {
      captions.forEach(function (record) { list.push(record.tween); });
      list.forEach(function (tween) {
        if (!tween) return;
        if (value && typeof tween.pause === 'function') tween.pause();
        else if (!value && typeof tween.resume === 'function') tween.resume();
      });
      lastPause = value;
    }
    if (!value) { if (pending && pending.ready && phase === 'ready') beginPhoto(pending.token); flushCaptions(); }
  }
  function setPaused(value) { requestedPause = !!value; syncPause(); }
  function cancel() {
    generation += 1; clearLoader(); cancelTweens(); pending = null; phase = 'idle';
    normalize(); restoreCaptions();
  }
  function reduceChanged(event) {
    reduced = !!event.matches;
    if (reduced) {
      kill(driftTween); driftTween = null;
      if (front) set(front, {scale: 1});
      if (pending && pending.ready) {
        kill(photoTween); photoTween = null;
        if (paused()) { phase = 'ready'; normalize(); }
        else commitPhoto(pending.token);
      }
      captions.forEach(function (record) { kill(record.tween); record.tween = null; set(record.element, {opacity: 1, y: 0}); });
    }
  }
  if (document.addEventListener) document.addEventListener('visibilitychange', syncPause);
  if (media && typeof media.addEventListener === 'function') media.addEventListener('change', reduceChanged);
  else if (media && typeof media.addListener === 'function') media.addListener(reduceChanged);
  window.SkyDeckSceneMotion = {requestPhoto: requestPhoto, revealCaption: revealCaption, setPaused: setPaused,
    cancel: cancel, getState: function () { return {active: !!front, currentKey: currentKey, currentSrc: currentSrc,
      pendingKey: pending ? pending.options.key : null, phase: phase, paused: paused(), reducedMotion: reduced,
      legacy: legacy(), buffers: front && back ? 2 : 0, captionCount: captions.length,
      pendingLoads: pending ? 1 : 0, usingGSAP: !!engine()}; }};
})(window, document);

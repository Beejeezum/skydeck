/* Local compatibility for the temporary Chromium 60 TV preview. No remote code. */
(function (window, document) {
  'use strict';
  if (window.SkyDeckLegacyTV) return;
  var P = window.Promise, css = window.CSS, forced = false;
  try { forced = new window.URL(window.location.href).searchParams.get('legacy') === '1'; } catch (ignored) {}
  var enabled = forced || !P || !P.allSettled || !P.prototype.finally ||
    !Array.prototype.flatMap || !window.Element || !window.Element.prototype.replaceChildren ||
    typeof window.AbortController !== 'function' || !css || !css.supports ||
    !css.supports('font-size', 'clamp(20px, 2vw, 40px)') || !css.supports('inset', '0');

  function define(target, name, value) {
    if (target && typeof target[name] !== 'function')
      Object.defineProperty(target, name, { value: value, writable: true, configurable: true });
  }
  function replaceChildren() {
    var fragment = document.createDocumentFragment();
    for (var i = 0; i < arguments.length; i++) {
      var item = arguments[i];
      fragment.appendChild(item && typeof item.nodeType === 'number' ? item : document.createTextNode(String(item)));
    }
    while (this.firstChild) this.removeChild(this.firstChild);
    this.appendChild(fragment);
  }
  [window.Element, window.DocumentFragment, window.Document].forEach(function (type) {
    if (type) define(type.prototype, 'replaceChildren', replaceChildren);
  });
  if (P) {
    define(P, 'allSettled', function (iterable) {
      var C = this;
      return new C(function (resolve, reject) {
        try {
          if (iterable == null || typeof iterable[Symbol.iterator] !== 'function') throw new TypeError('Expected an iterable');
          C.all(Array.from(iterable, function (item) {
            return C.resolve(item).then(function (value) { return { status: 'fulfilled', value: value }; },
              function (reason) { return { status: 'rejected', reason: reason }; });
          })).then(resolve, reject);
        } catch (error) { reject(error); }
      });
    });
    define(P.prototype, 'finally', function (callback) {
      var C = this.constructor || P;
      if (typeof callback !== 'function') return this.then(callback, callback);
      return this.then(function (value) {
        return C.resolve(callback()).then(function () { return value; });
      }, function (reason) {
        return C.resolve(callback()).then(function () { throw reason; });
      });
    });
  }
  define(Array.prototype, 'flatMap', function (callback, thisArg) {
    if (this == null) throw new TypeError('Invalid flatMap receiver');
    if (typeof callback !== 'function') throw new TypeError('Invalid flatMap callback');
    var source = Object(this), size = Number(source.length), result = [];
    size = isNaN(size) || size <= 0 ? 0 : Math.min(Math.floor(size), 9007199254740991);
    for (var i = 0; i < size; i++) {
      if (!(i in source)) continue;
      var mapped = callback.call(thisArg, source[i], i, source);
      if (Array.isArray(mapped)) {
        for (var j = 0; j < mapped.length; j++) if (j in mapped) result.push(mapped[j]);
      } else result.push(mapped);
    }
    return result;
  });

  function sameOrigin(value) {
    var url = new window.URL(value, window.location.href);
    if ((url.protocol !== 'http:' && url.protocol !== 'https:') || url.origin !== window.location.origin || url.username || url.password)
      throw new Error('Only same-origin requests are allowed');
    return url.href;
  }
  function fetchJson(value, headers) {
    return new P(function (resolve, reject) {
      var xhr, timer, done = false, maxBytes = 4 * 1024 * 1024;
      function finish(error, result, abort) {
        if (done) return;
        done = true;
        if (timer) window.clearTimeout(timer);
        if (xhr) {
          xhr.onload = xhr.onerror = xhr.onabort = xhr.ontimeout = xhr.onprogress = null;
          if (abort) try { xhr.abort(); } catch (ignored) { /* Already closed. */ }
        }
        if (error) reject(error); else resolve(result);
      }
      try {
        var url = sameOrigin(value);
        xhr = new window.XMLHttpRequest();
        xhr.open('GET', url, true);
        xhr.timeout = 10000;
        xhr.setRequestHeader('Accept', 'application/json');
        xhr.setRequestHeader('Cache-Control', 'no-cache');
        Object.keys(headers || {}).forEach(function (name) { xhr.setRequestHeader(name, headers[name]); });
        xhr.onload = function () {
          try {
            if (xhr.responseURL) sameOrigin(xhr.responseURL);
            if (xhr.status < 200 || xhr.status >= 300) throw new Error('Request failed');
            if (typeof xhr.responseText !== 'string' || xhr.responseText.length > maxBytes) throw new Error('Invalid response');
            var result = JSON.parse(xhr.responseText);
            finish(null, result);
          } catch (error) { finish(new Error('Invalid or unsuccessful JSON response')); }
        };
        xhr.onerror = function () { finish(new Error('Request failed')); };
        xhr.onabort = function () { finish(new Error('Request aborted')); };
        xhr.ontimeout = function () { finish(new Error('Request timed out'), null, true); };
        xhr.onprogress = function (event) { if (event.loaded > maxBytes) finish(new Error('Response too large'), null, true); };
        timer = window.setTimeout(function () { finish(new Error('Request timed out'), null, true); }, 10000);
        xhr.send();
      } catch (error) { finish(new Error('Local request could not be started'), null, true); }
    });
  }
  if (enabled) {
    document.documentElement.classList.add('legacy-tv');
    // Stop optional video/audio creation on the older GPU. Photos/data remain.
    window.SkyDeckWeatherMood = Object.freeze({
      update: function () {}, onGesture: function () {}, setMode: function () { return 'off'; },
      cycleMode: function () { return 'off'; }, getMode: function () { return 'off'; }, disabledForLegacy: true
    });
  }
  window.SkyDeckLegacyTV = Object.freeze({ enabled: enabled, fetchJson: fetchJson });
})(window, document);

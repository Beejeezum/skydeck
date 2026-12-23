/* Offline state-machine tests. No browser, network, timers or paid APIs. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../assets/scene-motion.js'), 'utf8');
let passed = 0;

function fixture(options = {}) {
  let clock = 0, nextTimer = 1;
  const images = [], tweens = [], timers = new Map(), events = {}, mediaEvents = {};
  const classes = () => { const values = new Set(); return {add: v => values.add(v), remove: v => values.delete(v), contains: v => values.has(v)}; };
  const element = () => ({style: {opacity: '1', backgroundImage: ''}, classList: classes(), textContent: ''});
  const nodes = {photoA: element(), photoB: element(), story: element(), annotation: element()};
  const document = {hidden: false, documentElement: {classList: classes()}, getElementById: id => options.noBuffers ? null : nodes[id], addEventListener: (key, fn) => events[key] = fn};
  const media = {matches: !!options.reduced, addEventListener: (key, fn) => mediaEvents[key] = fn};
  function apply(el, values) { for (const key of ['opacity', 'zIndex', 'scale', 'y']) if (values[key] !== undefined) el.style[key] = String(values[key]); }
  const gsap = {
    set: apply,
    to(el, vars) {
      const start = {...el.style};
      const tween = {el, vars, killed: false, paused: !!vars.paused, pauseCalls: 0, resumeCalls: 0,
        kill() { this.killed = true; }, pause() { this.paused = true; this.pauseCalls++; }, resume() { this.paused = false; this.resumeCalls++; },
        advance(progress) {
          if (this.killed || this.paused) return;
          for (const key of ['opacity', 'scale', 'y']) if (vars[key] !== undefined) {
            const initial = start[key] !== undefined ? +start[key] : key === 'scale' || key === 'opacity' ? 1 : 0;
            el.style[key] = String(initial + (+vars[key] - initial) * progress);
          }
          if (progress === 1 && vars.onComplete) vars.onComplete();
        }};
      tweens.push(tween); return tween;
    }
  };
  function Image() {
    this.naturalWidth = 800; this.removed = false;
    if (options.decode) this.decode = () => ({then: (resolve, reject) => { this.resolve = resolve; this.reject = reject; }});
    images.push(this);
  }
  Image.prototype.removeAttribute = function (name) { if (name === 'src') this.removed = true; };
  const window = {Image, performance: {now: () => clock}, matchMedia: () => media,
    SkyDeckLegacyTV: {enabled: !!options.legacy},
    setTimeout: (fn, ms) => { const id = nextTimer++; timers.set(id, {fn, ms}); return id; },
    clearTimeout: id => timers.delete(id)};
  if (options.gsap !== false) window.gsap = gsap;
  const context = {window, document, Date, console};
  vm.createContext(context); vm.runInContext(source, context);
  const api = window.SkyDeckSceneMotion;
  return {api, nodes, images, tweens, timers, element, document, media, events,
    advance: ms => clock += ms,
    load(index = images.length - 1) { images[index].onload(); },
    decode(index = images.length - 1) { images[index].resolve(); },
    fail(index = images.length - 1) { images[index].onerror(); },
    blend() { return tweens.filter(t => t.vars.duration === 2.05 && !t.killed).at(-1); },
    reduce(value) { media.matches = value; mediaEvents.change({matches: value}); },
    first(key = 'a', src = 'assets/a.jpg', commit = () => {}) { api.requestPhoto({key, src, onCommit: commit}); this.load(); if (options.decode) this.decode(); }
  };
}
function check(name, run) { run(); passed++; console.log('PASS ' + name); }

check('decoded preload gates first image and metadata', () => {
  const f = fixture({decode: true}); const commits = [];
  f.api.requestPhoto({key: 'a', src: 'assets/a.jpg', onCommit: e => commits.push(e.key)});
  assert.equal(f.api.getState().phase, 'loading'); f.load(); assert.equal(commits.length, 0);
  f.decode(); assert.deepEqual(commits, ['a']); assert.equal(f.api.getState().currentSrc, 'assets/a.jpg');
  assert.equal(f.api.getState().buffers, 2); assert.equal(f.api.getState().pendingLoads, 0);
});
check('opaque old layer prevents a double-alpha brightness dip', () => {
  const f = fixture(); let credit = 'A'; f.first();
  const old = Object.values(f.nodes).find(n => n.style.backgroundImage.includes('assets/a.jpg'));
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', captionElement: f.nodes.story, onCommit: () => credit = 'B'}); f.load();
  const blend = f.blend(); assert.equal(blend.vars.duration, 2.05); assert.ok(blend.vars.delay >= .24);
  assert.equal(+old.style.opacity, 1); assert.equal(credit, 'A');
  for (const progress of [.1, .3, .5, .8]) { blend.advance(progress); assert.equal(+old.style.opacity, 1); assert.equal(+old.style.opacity * (1 - +blend.el.style.opacity) + +blend.el.style.opacity, 1); }
  assert.equal(credit, 'A'); blend.advance(1); assert.equal(credit, 'B'); assert.equal(+blend.el.style.opacity, 1); assert.equal(+old.style.opacity, 0);
});
check('failed load/decode keeps the committed image and credit', () => {
  const f = fixture({decode: true}); let credit = 'A', errors = 0; f.first();
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => credit = 'B', onError: () => errors++}); f.load(); f.images.at(-1).reject();
  assert.equal(credit, 'A'); assert.equal(errors, 1); assert.equal(f.api.getState().currentKey, 'a');
  assert.equal(f.api.getState().phase, 'idle'); assert.equal(f.api.getState().pendingLoads, 0);
});
check('rapid next invalidates stale load/decode/tween callbacks', () => {
  const f = fixture(); const commits = []; f.first();
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => commits.push('b')});
  const staleLoad = f.images.at(-1).onload; f.load(); const staleTween = f.blend();
  f.api.requestPhoto({key: 'c', src: 'assets/c.jpg', onCommit: () => commits.push('c')});
  staleLoad(); staleTween.vars.onComplete(); assert.deepEqual(commits, []);
  f.load(); f.blend().advance(1); assert.deepEqual(commits, ['c']); assert.equal(f.api.getState().currentKey, 'c');
});
check('same image and pending key do not reload/restart and newest callback wins', () => {
  const f = fixture(); f.first(); const count = f.images.length;
  assert.equal(f.api.requestPhoto({key: 'another-label', src: 'assets/a.jpg'}).status, 'current'); assert.equal(f.images.length, count);
  const commits = []; f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => commits.push('old')}); f.load();
  const blend = f.blend(), tweenCount = f.tweens.length;
  for (let i = 0; i < 60; i++) { f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => commits.push('new')}); f.api.setPaused(false); }
  assert.equal(f.blend(), blend); assert.equal(f.tweens.length, tweenCount); blend.advance(1); assert.deepEqual(commits, ['new']);
});
check('returning to the current photo cancels an outstanding request', () => {
  const f = fixture(); f.first(); let stale = false;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => stale = true}); const callback = f.images.at(-1).onload;
  assert.equal(f.api.requestPhoto({key: 'a', src: 'assets/a.jpg'}).status, 'current'); callback();
  assert.equal(stale, false); assert.equal(f.images.length, 2); assert.equal(f.api.getState().currentKey, 'a');
});
check('whole-caption reveal waits for the matching settled photo and deduplicates', () => {
  const f = fixture(); f.first(); let writes = 0;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'});
  f.api.revealCaption({key: 'fact-b', photoKey: 'b', element: f.nodes.annotation, onCommit: () => { writes++; f.nodes.annotation.textContent = 'B fact'; }});
  assert.equal(writes, 0); f.load(); assert.equal(writes, 0); f.blend().advance(1); assert.equal(writes, 1);
  const count = f.tweens.length;
  f.api.revealCaption({key: 'fact-b', photoKey: 'b', element: f.nodes.annotation, onCommit: () => writes++});
  assert.equal(writes, 1); assert.equal(f.tweens.length, count);
});
check('caption callbacks from a failed or cancelled photo never commit', () => {
  const f = fixture(); f.first(); let writes = 0;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'});
  f.api.revealCaption({key: 'b-caption', photoKey: 'b', element: f.nodes.annotation, onCommit: () => writes++});
  f.fail(); assert.equal(writes, 0); f.api.cancel(); assert.equal(writes, 0); assert.equal(+f.nodes.annotation.style.opacity, 1);
});
check('pause holds decoded images and freezes/resumes the same blend', () => {
  const f = fixture(); f.first(); f.api.setPaused(true); let committed = false;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => committed = true}); f.load();
  assert.equal(f.api.getState().phase, 'ready'); assert.equal(committed, false);
  f.api.setPaused(false); const blend = f.blend(); blend.advance(.3); const opacity = blend.el.style.opacity;
  f.api.setPaused(true); blend.advance(1); assert.equal(blend.el.style.opacity, opacity); assert.equal(committed, false);
  f.api.setPaused(false); blend.advance(1); assert.equal(committed, true);
});
check('document visibility pauses independently of caller state', () => {
  const f = fixture(); f.first(); f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'}); f.load(); const blend = f.blend();
  f.document.hidden = true; f.events.visibilitychange(); assert.equal(blend.paused, true); f.api.setPaused(false); assert.equal(blend.paused, true);
  f.document.hidden = false; f.events.visibilitychange(); assert.equal(blend.paused, false);
});
check('legacy uses opacity only with no drift or translated captions', () => {
  const f = fixture({legacy: true}); f.first(); f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', captionElement: f.nodes.story}); f.load(); f.blend().advance(1);
  assert.equal(f.tweens.some(t => t.vars.scale !== undefined), false);
  assert.equal(f.tweens.some(t => t.vars.y && t.vars.y !== 0), false);
});
check('reduced motion is static, including a preference change during pause', () => {
  const reduced = fixture({reduced: true}); reduced.first(); reduced.api.requestPhoto({key: 'b', src: 'assets/b.jpg'}); reduced.load();
  assert.equal(reduced.api.getState().currentKey, 'b'); assert.equal(reduced.tweens.length, 0);
  const f = fixture(); f.first(); f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'}); f.load(); f.api.setPaused(true); f.reduce(true); f.api.setPaused(false);
  assert.equal(f.api.getState().currentKey, 'b'); assert.equal(f.api.getState().phase, 'idle');
});
check('missing GSAP falls back to decoded static swaps', () => {
  const f = fixture({gsap: false, decode: true}); f.first(); let committed = false;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onCommit: () => committed = true}); f.load(); assert.equal(committed, false); f.decode();
  assert.equal(committed, true); assert.equal(f.api.getState().usingGSAP, false);
});
check('timeout preserves the old image and bounds retry/toast churn', () => {
  const f = fixture(); f.first(); let errors = 0;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', onError: () => errors++});
  const timer = [...f.timers.values()].find(t => t.ms === 15000); timer.fn();
  assert.equal(errors, 1); assert.equal(f.api.getState().currentKey, 'a'); assert.equal(f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'}).status, 'unavailable');
  f.advance(10001); assert.equal(f.api.requestPhoto({key: 'b', src: 'assets/b.jpg'}).status, 'loading');
});
check('leaving photo scenes cancels work and restores readable static captions', () => {
  const f = fixture(); f.first(); let stale = false;
  f.api.requestPhoto({key: 'b', src: 'assets/b.jpg', captionElement: f.nodes.story, onCommit: () => stale = true});
  const callback = f.images.at(-1).onload; f.api.cancel(); callback();
  assert.equal(stale, false); assert.equal(+f.nodes.story.style.opacity, 1); assert.equal(f.api.getState().pendingKey, null);
});
check('buffer and caption bookkeeping stay bounded and external URLs are rejected', () => {
  const f = fixture(); f.first();
  for (let i = 0; i < 12; i++) f.api.revealCaption({key: 'fact-' + i, element: f.element()});
  assert.equal(f.api.getState().captionCount, 8); assert.equal(f.api.getState().buffers, 2);
  const before = f.images.length; assert.equal(f.api.requestPhoto({key: 'external', src: 'https://example.com/photo.jpg'}).status, 'unavailable'); assert.equal(f.images.length, before);
  assert.equal(fixture({noBuffers: true}).api.requestPhoto({key: 'a', src: 'assets/a.jpg'}).status, 'unavailable');
});
check('official vendored core is pinned and code avoids modern-only dependencies', () => {
  const vendor = require('../assets/vendor/gsap-3.15.0.min.js'); assert.equal(vendor.gsap.version, '3.15.0');
  assert.doesNotMatch(source, /\b(?:const|let|class)\s+[A-Za-z_$]|=>|\.replaceChildren\(|AbortController/);
  const notice = JSON.parse(fs.readFileSync(path.join(__dirname, '../assets/vendor/gsap-3.15.0.NOTICE.json')));
  assert.match(notice.licenseUrl, /gsap.com/); assert.doesNotMatch(notice.license, /MIT/);
});
console.log('PASS ' + passed + ' scene motion checks; offline fake DOM/GSAP, no hardware claims.');

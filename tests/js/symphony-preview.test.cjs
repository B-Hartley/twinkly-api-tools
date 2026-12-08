const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function fixture(audioEnabled = true) {
  let Card, now = 0, nextRaf = 0;
  const waiting = [], painted = [], house = [], cleared = [], rafs = new Map();
  const audio = {currentTime: 0, pause() {this.paused = true;}};
  const elements = {
    soundtrack: audio, seek: {value: 0}, status: {textContent: ''}, scene: {textContent: ''},
    acts: {options: [], add(option) {this.options.push(option);}},
  };
  const context = vm.createContext({
    HTMLElement: class {}, customElements: {get: () => undefined, define: (name, cls) => {Card = cls;}},
    atob: s => Buffer.from(s, 'base64').toString('binary'),
    performance: {now: () => now},
    requestAnimationFrame: fn => {rafs.set(++nextRaf, fn); return nextRaf;},
    cancelAnimationFrame: id => rafs.delete(id),
  });
  vm.runInContext(fs.readFileSync('examples/symphony-frame-adapter.js', 'utf8'), context);
  vm.runInContext(fs.readFileSync('examples/symphony-preview-card.js', 'utf8'), context);
  const card = new Card();
  card.$ = id => elements[id];
  const canvas = {width: 900, height: 480, getContext: () => ({clearRect: (...bounds) => cleared.push(bounds)})};
  card.shadowRoot = {querySelector: () => canvas};
  card.generation = 0; card.position = 0; card.epoch = 0;
  card.running = true; card.cache = new Map(); card.audioUrl = audioEnabled ? 'local-audio' : null;
  card._hass = {callWS: req => new Promise(resolve => waiting.push({start: req.start_frame, resolve: () => resolve({
    start_frame: req.start_frame, fps: 15, format: 'RGB', house_timeline: [],
    leaves: [{key: 'leaf', count: 1}], points: [[0, 0]], acts: [],
    frames: Array.from({length: 15}, (_, offset) => {
      const index = req.start_frame + offset;
      return Buffer.from([index >> 8, index & 255, 1]).toString('base64');
    }),
  })}))};
  card.getAdapter = () => card.adapter ||= new context.SymphonyFrameAdapter(card._hass, {}, 1);
  card.draw = index => {
    const frame = card.cache.get(index);
    painted.push({index, encoded: frame.charCodeAt(0) * 256 + frame.charCodeAt(1)});
  };
  card.drawHouse = seconds => house.push(seconds);
  return {card, audio, waiting, painted, house, cleared, elements, rafs,
    advance(seconds) {now = seconds * 1000; audio.currentTime = seconds;},
    resolve(start) {const at = waiting.findIndex(item => item.start === start); assert.notEqual(at, -1); waiting.splice(at, 1)[0].resolve();},
  };
}

test('slow preview responses paint the current buffered audio frame', async () => {
  const f = fixture(), pending = f.card.tick(0);
  f.advance(0.2); f.resolve(0); await pending;
  assert.deepEqual(f.painted, [{index: 3, encoded: 3}]);
  assert.equal(f.card.position, 3);
  assert.equal(f.rafs.size, 1);
});

test('silent preview keeps its monotonic clock while loading frames', async () => {
  const f = fixture(false), pending = f.card.tick(0);
  f.advance(0.2); f.resolve(0); await pending;
  assert.equal(f.card.epoch, 0);
  assert.deepEqual(f.painted, [{index: 3, encoded: 3}]);
});

test('preview still paints completed work when audio outruns the buffered block', async () => {
  const f = fixture(), pending = f.card.tick(0);
  f.advance(1.5); f.resolve(0); await pending;
  assert.deepEqual(f.painted, [{index: 0, encoded: 0}]);
  assert.equal(f.audio.currentTime, 1.5);
  assert.equal(f.rafs.size, 1);
});

test('seeking invalidates the previous asynchronous frame', async () => {
  const f = fixture(), pending = f.card.tick(0);
  const seek = f.card.seek(1800);
  f.resolve(0); await pending;
  assert.deepEqual(f.painted, []);
  f.resolve(1800); await seek;
  assert.deepEqual(f.painted, [{index: 1800, encoded: 1800}]);
  assert.equal(f.audio.currentTime, 120);
  assert.equal(f.rafs.size, 0);
});

test('a frame completing at the end clears mapped LEDs and house output', async () => {
  const f = fixture(false);
  const opening = f.card.tick(0); f.resolve(0); await opening;
  assert.equal(f.painted.length, 1);
  f.advance(239.9);
  const pending = f.card.tick(0);
  f.advance(240); f.resolve(3585); await pending;
  assert.equal(f.card.running, false);
  assert.equal(f.card.position, 3599);
  assert.equal(f.house.at(-1), 240);
  assert.deepEqual(f.cleared, [[0, 0, 900, 480]]);
  assert.match(f.elements.scene.textContent, /240.*finished/);
  assert.equal(f.rafs.size, 0);
});

test('an unexpectedly early audio end reports its actual position and clears output', () => {
  const f = fixture();
  f.advance(200); f.card.finish(f.audio.currentTime);
  assert.equal(f.card.running, false);
  assert.equal(f.card.position, 3000);
  assert.equal(f.elements.seek.value, 3000);
  assert.match(f.elements.scene.textContent, /200\.0 s.*ended early/);
  assert.doesNotMatch(f.elements.scene.textContent, /finished|240/);
  assert.match(f.elements.status.textContent, /before.*score completed/);
  assert.deepEqual(f.cleared, [[0, 0, 900, 480]]);
  assert.equal(f.house.at(-1), 240);
});

test('audio ending within the accepted duration tolerance finishes normally', () => {
  for (const seconds of [239.9, 240]) {
    const f = fixture();
    f.advance(seconds); f.card.finish(f.audio.currentTime);
    assert.equal(f.card.position, 3599);
    assert.match(f.elements.scene.textContent, /240.*finished/);
    assert.doesNotMatch(f.elements.scene.textContent, /early/);
  }
});

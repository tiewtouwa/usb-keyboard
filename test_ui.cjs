// Optional offline UI test: node test_ui.cjs (requires jsdom). No USB or HTTP.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require('jsdom');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');

async function testControls(wide) {
  const calls = [];
  let mouseGate, stateGate;
  const page = new JSDOM(html, {
    url: 'http://localhost:8765/#000000', runScripts: 'dangerously', pretendToBeVisual: true,
    beforeParse(w) {
      w.matchMedia = () => ({matches: wide, addEventListener() {}});
      w.fetch = async (path, options) => {
        if (path !== '/state') calls.push([path, ...JSON.parse(options.body)]);
        if (path === '/mouse' && mouseGate) await mouseGate;
        if (path === '/state' && stateGate) await stateGate;
        return {ok: true, json: async () => ({ready: true, on: true, pending: true, drag: false, version: '0.0.3'})};
      };
    }
  });
  const $ = id => page.window.document.getElementById(id);
  function select(id, value) {
    $(id).value = value;
    $(id).onchange();
  }
  function draft(text) {
    $('draft').value = text;
    $('draft').oninput();
  }
  try {
    await new Promise(resolve => setImmediate(resolve));
    const doc = page.window.document;
    doc.querySelector('[data-name="A"]').click();
    const pad = $('pad');
    pad.setPointerCapture = () => {};
    const start = {pointerId: 1, clientX: 60, clientY: 50};
    pad.onpointerdown(start);
    pad.onpointermove({...start, clientX: 80, clientY: 30});
    pad.onpointerup({...start, type: 'pointerup'});
    $('drag').click();
    $('drag').click();
    doc.querySelector('[data-click="1"]').click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls.splice(0), [
      ['/key',4,0], ['/mouse',0,33,-33,0], ['/mouse',1,0,0,0],
      ['/mouse',0,0,0,0], ['/click',1]
    ]);
    // Simulate USB backpressure while dragging. Never replay stale motion
    // after a timeout, and keep the button release in either case.
    const settle = () => new Promise(resolve => setImmediate(resolve));
    for (const timeout of [false, true]) {
      $('drag').click();
      await settle();
      let finish;
      mouseGate = new Promise((resolve,reject) => {
        finish = () => timeout ? reject(Error('USB timeout')) : resolve();
      });
      pad.onpointerdown(start);
      for(let i=1;i<=20;i++){
        pad.onpointermove({...start,clientX:start.clientX+i*20});
        page.window.flush();
        await settle();
      }
      pad.onpointerup({...start,type:'pointerup'});
      $('drag').click();
      assert.deepEqual(calls.splice(0), [['/mouse',1,0,0,0],['/mouse',1,33,0,0]]);
      mouseGate = null;
      finish();
      await settle();
      if (!timeout) assert.deepEqual(calls.shift(), ['/mouse',1,127,0,0]);
      assert.deepEqual(calls.splice(0), [['/mouse',0,0,0,0]]);
    }
    // A round trip while another request is in flight has no net movement.
    // Neither a delayed nor a concurrent state poll may cancel the drag.
    let finishMouse, finishPoll;
    stateGate = new Promise(resolve => {finishPoll = resolve});
    const oldPoll = page.window.refresh();
    stateGate = null;
    mouseGate = new Promise(resolve => {finishMouse = resolve});
    $('drag').click();
    await page.window.refresh();
    assert.equal($('drag').textContent, '松开');
    pad.onpointerdown(start);
    for(const offset of [60,120,60,0]){
      pad.onpointermove({...start,clientX:start.clientX+offset});
      page.window.flush();
    }
    pad.onpointerup({...start,type:'pointerup'});
    mouseGate = null;
    finishMouse();
    await settle();
    finishPoll();
    await oldPoll;
    assert.equal($('drag').textContent, '松开');
    Object.defineProperty(doc, 'hidden', {value:true, configurable:true});
    doc.dispatchEvent(new page.window.Event('visibilitychange'));
    delete doc.hidden;
    await settle();
    assert.deepEqual(calls.splice(0), [['/mouse',1,0,0,0],['/mouse',0,0,0,0]]);
    assert(!$('edit').hidden);
    $('edit').click();
    assert(!$('composer').hidden);
    select('system', '1');
    assert.equal($('method').value, 'vuc');
    draft('你\n好');
    await $('typeText').onclick();
    // vuc4f60 + Space, literal space, vuc597d + Space. No modifiers.
    const keys = [25,24,6,33,9,35,39,44, 44, 25,24,6,34,38,36,7,44];
    assert.deepEqual(calls.splice(0), keys.map(code => ['/key', code, 0]));
    draft('我再试一下');
    await $('typeText').onclick();
    const names = 'abcdefghijklmnopqrstuvwxyz1234567890';
    const typed = calls.splice(0).map(([path, code, mods]) => {
      assert.equal(path, '/key');
      assert.equal(mods, 0);
      return code === 44 ? ' ' : names[code - 4];
    }).join('');
    assert.equal(typed, 'vuc6211 vuc518d vuc8bd5 vuc4e00 vuc4e0b ');
    draft('你😀');
    await $('typeText').onclick();
    assert.equal(calls.length, 0);
    draft('你好');
    const sending = $('typeText').onclick();
    await Promise.resolve();
    assert($('method').disabled);
    $('typeText').click();
    await sending;
    assert.deepEqual(calls.splice(0), keys.slice(0, 8).map(code => ['/key', code, 0]));
    assert(!$('draft').readOnly && !$('method').disabled);
    select('method', 'alt');
    for (const mode of [1, 0, 2]) {
      select('system', String(mode));
      assert.equal($('method').value, ['linux','alt','mac'][mode]);
      await $('typeText').onclick();
      assert.deepEqual(calls.splice(0), [['/unicode', mode, 0x4f60], ['/unicode', mode, 0x597d]]);
    }
    for (const mode of [1, 0, 2]) {
      select('system', String(mode));
      select('method', 'direct');
      draft('Hi! 42');
      await $('typeText').onclick();
      assert.deepEqual(calls.splice(0), [
        ['/key',11,2], ['/key',12,0], ['/key',30,2],
        ['/key',44,0], ['/key',33,0], ['/key',31,0]
      ]);
    }
    select('system', '1');
    assert.equal($('method').value, 'direct');
    draft('“I’m”\n');
    await $('typeText').onclick();
    assert.deepEqual(calls.splice(0), [
      ['/key',52,2], ['/key',12,2], ['/key',52,0],
      ['/key',16,0], ['/key',52,2], ['/key',44,0]
    ]);
    draft(Array.from({length:95}, (_,i) => String.fromCharCode(32+i)).join(''));
    await $('typeText').onclick();
    assert.equal(new Set(calls.splice(0).map(call => call.join(','))).size, 95);
    draft('Hello你好');
    await $('typeText').onclick();
    assert.equal(calls.length, 0);
    assert.match($('toast').textContent, /整段未发送/);
    $('clear').click();
    assert.equal($('draft').value, '');
    $('edit').click();
    assert(!$('app').hidden);
    console.log(wide ? 'Wide layout OK' : 'Narrow layout OK');
  } finally {
    await new Promise(resolve => setImmediate(resolve));
    page.window.close();
  }
}
testControls(false).then(() => testControls(true)).catch(e => {console.error(e); process.exitCode = 1});

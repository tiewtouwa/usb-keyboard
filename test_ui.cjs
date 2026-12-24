// Optional offline UI test: node test_ui.cjs (requires jsdom). No USB or HTTP.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require('jsdom');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');

async function testComposer(wide) {
  const calls = [];
  const page = new JSDOM(html, {
    url: 'http://localhost:8765/#000000', runScripts: 'dangerously', pretendToBeVisual: true,
    beforeParse(w) {
      w.matchMedia = () => ({matches: wide, addEventListener() {}});
      w.fetch = async (path, options) => {
        if (path !== '/state') calls.push([path, ...JSON.parse(options.body)]);
        return {ok: true, json: async () => ({ready: true, on: true, pending: true, version: '0.0.2'})};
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
testComposer(false).then(() => testComposer(true)).catch(e => {console.error(e); process.exitCode = 1});

// Runs the small script duckduckgo answers in place of a result list (HTTP 202)
// and prints the link the script would ask next, which carries its answer.
//
//   node challenge_runner.js '<JSON: {"<html fragment>": <length>, ...}>'  < the script
//   -> {"link": "/d.js?...&jsa=...", "unknown": ["<a fragment whose length is not in the table>", ...]}
//
// The script is somebody else's code, so it gets nothing of this process: it
// runs in an empty context of its own (no require, no process, no host
// object), with a time limit, and only text comes back out. Everything it
// touches (document, window, performance, DDG.deep.initialize, atob, btoa)
// is defined inside that context by the prelude below.
'use strict';
const vm = require('vm');

const lengths = JSON.parse(process.argv[2] || '{}');
let script = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { script += chunk; });
process.stdin.on('end', () => {
  const prelude = `
    var __lengths = ${JSON.stringify(lengths)};
    var __unknown = [];
    var __link = null;
    var __b64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    function btoa(text) {
      text = String(text); var out = '';
      for (var i = 0; i < text.length; i += 3) {
        var a = text.charCodeAt(i), b = text.charCodeAt(i + 1), c = text.charCodeAt(i + 2);
        var n = (a << 16) | ((b || 0) << 8) | (c || 0);
        out += __b64[(n >> 18) & 63] + __b64[(n >> 12) & 63] + (isNaN(b) ? '=' : __b64[(n >> 6) & 63]) + (isNaN(c) ? '=' : __b64[n & 63]);
      }
      return out;
    }
    function atob(text) {
      text = String(text).replace(/=+$/, ''); var out = '', bits = 0, n = 0;
      for (var i = 0; i < text.length; i++) {
        var v = __b64.indexOf(text[i]); if (v < 0) continue;
        n = (n << 6) | v; bits += 6;
        if (bits >= 8) { bits -= 8; out += String.fromCharCode((n >> bits) & 255); }
      }
      return out;
    }
    // the script measures what a browser makes of a broken HTML fragment: element.innerHTML.length
    var document = { createElement: function () {
      var raw = '';
      return {
        set innerHTML(value) { raw = String(value); },
        get innerHTML() {
          if (!Object.prototype.hasOwnProperty.call(__lengths, raw)) { __unknown.push(raw); return ''; }
          return { length: __lengths[raw] };
        }
      };
    } };
    var window = {};
    var performance = { now: function () { return Date.now(); } };
    var DDG = { deep: { initialize: function (link) { __link = String(link); } } };
  `;
  const finish = `
    if (typeof window.execDeep === 'function') { window.execDeep(); }
    JSON.stringify({ link: __link, unknown: __unknown });
  `;
  let out;
  try {
    const context = vm.createContext(Object.create(null));
    vm.runInContext(prelude, context, { timeout: 1000 });
    vm.runInContext(script, context, { timeout: 4000 });
    out = vm.runInContext(finish, context, { timeout: 4000 });
  } catch (error) {
    out = JSON.stringify({ link: null, unknown: [], error: String(error && error.message || error).slice(0, 300) });
  }
  process.stdout.write(String(out));
});

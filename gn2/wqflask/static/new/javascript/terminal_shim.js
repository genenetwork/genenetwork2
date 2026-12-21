/* A Terminal that is a <pre>.
 *
 * Five pages (loading, rqtl_error, streaming, wgcna_setup, gn3_wgcna_results)
 * drive an xterm.js terminal to show a tool's output.  xterm.js is served from
 * the profile's JS tree, not from this repository, and when that asset is
 * missing the page died with "ReferenceError: Terminal is not defined" -- the
 * progress page showed nothing at all, which is how a missing static file
 * looked like a broken mapping.
 *
 * This file defines the small part of the xterm API those pages use (open,
 * writeln, write, clear) on top of a scrolling <pre>.  Load it *after* the
 * xterm script tag: when the real Terminal is there, nothing happens.
 */
(function () {
  if (typeof window.Terminal !== "undefined") {
    return;
  }
  window.Terminal = function () {
    var screen = document.createElement("pre");
    screen.className = "gn-terminal-fallback";
    screen.style.cssText =
      "white-space:pre-wrap;background:#000;color:#cfc;padding:8px;margin:0;" +
      "max-height:60vh;overflow-y:auto;font-size:12px;line-height:1.35";
    function append(text) {
      screen.appendChild(document.createTextNode(text == null ? "" : String(text)));
      screen.scrollTop = screen.scrollHeight;
    }
    return {
      open: function (element) {
        if (element) { element.appendChild(screen); }
      },
      write: append,
      writeln: function (text) { append((text == null ? "" : String(text)) + "\n"); },
      clear: function () { screen.textContent = ""; },
      dispose: function () { if (screen.parentNode) { screen.parentNode.removeChild(screen); } }
    };
  };
  if (window.console && console.warn) {
    console.warn("xterm.js is not available; the progress log is plain text " +
                 "(new/javascript/terminal_shim.js)");
  }
})();

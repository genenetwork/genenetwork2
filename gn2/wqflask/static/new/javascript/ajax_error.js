/* What the server said, when an ajax call fails.
 *
 * The loading page used to put `xhr.statusText` on screen, which for a failed
 * mapping is the status phrase and nothing else: "INTERNAL SERVER ERROR".  The
 * explanation the server had sent (an rqtl_error page, or a JSON body) was
 * thrown away, so every mapping defect looked identical to the person using
 * the page.
 *
 * The server now answers an ajax caller with JSON ({"error": ..., "status":
 * ...}); this returns that text, and falls back to the response body and then to
 * the status line for answers that did not come from GN2 at all (nginx's 502,
 * a proxy's 504).
 */
function gn2AjaxErrorMessage(xhr) {
  if (!xhr) {
    return "The request failed before it reached the server.";
  }

  var data = xhr.responseJSON;
  if (!data) {
    var body = (xhr.responseText || "").trim();
    if (body.charAt(0) === "{") {
      try {
        data = JSON.parse(body);
      } catch (err) {
        data = null;
      }
    }
  }
  if (data && (data.error || data.message)) {
    return data.error || data.message;
  }

  var text = (xhr.responseText || "").trim();
  if (text && text.charAt(0) !== "<") {
    return text;
  }
  if (text) {
    var title = text.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
    if (title && title[1].trim()) {
      return title[1].trim();
    }
  }

  if (xhr.status === 0) {
    return "The server could not be reached: the request did not complete. "
      + "Check that this instance is still running.";
  }
  return "The server answered " + xhr.status + " "
    + (xhr.statusText || "") + " and gave no explanation.";
}

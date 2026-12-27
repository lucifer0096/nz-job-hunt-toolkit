/*
 * NZ Jobs Toolkit - one-click JD capture bookmarklet (issue #5)
 *
 * User-initiated only: click this bookmarklet while viewing ONE job listing.
 * It reads the visible title/company/location/description on the current page
 * and sends them to the local intake server (http://127.0.0.1:8765/intake).
 * If the local server is not running, it copies structured plain text to the
 * clipboard so it can be pasted into the app's Discovery > Apply-link workflow.
 *
 * No bulk scraping, no background requests, no cookies, no login, no analytics.
 * Respect each job board's terms of use and only capture listings you are
 * entitled to view and process for your own job search.
 */
(function () {
  "use strict";

  var INTAKE_URL = "http://127.0.0.1:8765/intake";
  var TOAST_ID = "__nz_job_hunt_toast";

  function cleanText(value) {
    return String(value || "")
      .replace(/\u00a0/g, " ")
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .replace(/[ \t]{2,}/g, " ")
      .trim();
  }

  function oneLine(value) {
    return cleanText(value).replace(/\s+/g, " ").trim();
  }

  function elementText(el) {
    if (!el) return "";
    var text = typeof el.innerText === "string" ? el.innerText : (el.textContent || "");
    return cleanText(text);
  }

  function pickText(doc, selectors) {
    for (var i = 0; i < selectors.length; i++) {
      var nodes;
      try {
        nodes = doc.querySelectorAll(selectors[i]);
      } catch (e) {
        continue;
      }
      for (var j = 0; j < nodes.length; j++) {
        var value = cleanText(elementText(nodes[j]));
        if (value) return value;
      }
    }
    return "";
  }

  function pickFirstLine(doc, selectors) {
    var value = pickText(doc, selectors);
    if (!value) return "";
    return value.split("\n")[0].trim();
  }

  function metaContent(doc, names) {
    for (var i = 0; i < names.length; i++) {
      var el = doc.querySelector('meta[property="' + names[i] + '"], meta[name="' + names[i] + '"]');
      if (el) {
        var content = cleanText(el.getAttribute("content") || "");
        if (content) return content;
      }
    }
    return "";
  }

  function htmlToText(html) {
    return cleanText(
      String(html || "")
        .replace(/<\s*br\s*\/?\s*>/gi, "\n")
        .replace(/<\/(p|div|li|h[1-6]|tr)>/gi, "\n")
        .replace(/<li[^>]*>/gi, "- ")
        .replace(/<[^>]+>/g, " ")
        .replace(/&nbsp;/gi, " ")
        .replace(/&amp;/gi, "&")
        .replace(/&lt;/gi, "<")
        .replace(/&gt;/gi, ">")
        .replace(/&quot;/gi, '"')
        .replace(/&#39;|&apos;/gi, "'")
    );
  }

  function parseJsonLd(doc) {
    var out = {};
    var scripts;
    try {
      scripts = doc.querySelectorAll('script[type="application/ld+json"]');
    } catch (e) {
      return out;
    }
    function visit(node) {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) {
        node.forEach(visit);
        return;
      }
      var types = Array.isArray(node["@type"]) ? node["@type"] : [node["@type"]];
      var isJob = false;
      for (var i = 0; i < types.length; i++) {
        if (String(types[i] || "").toLowerCase() === "jobposting") isJob = true;
      }
      if (isJob && !out.title) {
        out.title = oneLine(node.title || "");
        out.description = htmlToText(node.description || "");
        var org = node.hiringOrganization;
        out.company = oneLine((org && (org.name || org.legalName)) || "");
        var loc = node.jobLocation;
        if (Array.isArray(loc)) loc = loc[0];
        if (loc) {
          var addr = loc.address || loc;
          out.location = oneLine(
            (typeof addr === "string" ? addr : [addr.addressLocality, addr.addressRegion, addr.addressCountry, loc.name].filter(Boolean).join(", "))
          );
        }
        out.url = oneLine(node.url || "");
      }
      if (node["@graph"]) visit(node["@graph"]);
    }
    for (var i = 0; i < scripts.length; i++) {
      try {
        visit(JSON.parse(scripts[i].textContent || ""));
      } catch (e) {
        // Ignore malformed JSON-LD; DOM extraction remains available.
      }
    }
    return out;
  }

  function detectSource(url) {
    var u = String(url || "").toLowerCase();
    if (u.indexOf("seek.co.nz") >= 0 || u.indexOf("seek.com") >= 0) return "seek";
    if (u.indexOf("trademe.co.nz") >= 0) return "trademe";
    if (u.indexOf("linkedin.com") >= 0) return "linkedin";
    if (u.indexOf("jobs.govt.nz") >= 0 || u.indexOf("governmentjobs.govt.nz") >= 0 || u.indexOf(".govt.nz") >= 0) return "govt";
    return "web";
  }

  function stripTitleSuffix(title) {
    return oneLine(title)
      .replace(/\s+[|\-]\s+(SEEK|Trade Me Jobs|LinkedIn|NZ Government Jobs|Jobs\.govt\.nz).*$/i, "")
      .trim();
  }

  function extractJob(doc, loc) {
    doc = doc || (typeof document !== "undefined" ? document : null);
    loc = loc || (typeof location !== "undefined" ? location : null);
    if (!doc) {
      return { title: "", company: "", location: "", source: "web", url: "", text: "" };
    }
    var url = String((loc && (loc.href || loc.toString && loc.toString())) || doc.URL || doc.location || "");
    var source = detectSource(url);
    var jsonLd = parseJsonLd(doc);

    var titleSelectors = [];
    var companySelectors = [];
    var locationSelectors = [];
    var descriptionSelectors = [];

    if (source === "seek") {
      titleSelectors = ['[data-automation="job-detail-title"]', 'h1[data-automation="job-detail-title"]', "h1"];
      companySelectors = ['[data-automation="advertiser-name"]', '[data-automation="job-detail-advertiser"]', '[data-automation="advertiser-name"] a'];
      locationSelectors = ['[data-automation="job-detail-location"]', '[data-automation="job-detail-location"] a'];
      descriptionSelectors = ['[data-automation="jobDescription"]', '[data-automation="job-detail-description"]', '[data-testid="jobDescription"]', '[data-automation="jobAdDetails"]'];
    } else if (source === "trademe") {
      titleSelectors = ['[data-testid="job-title"]', '[data-testid="jobTitle"]', '[data-testid*="job-title"]', "h1"];
      companySelectors = ['[data-testid="company-name"]', '[data-testid="companyName"]', '[data-testid*="company"]', '[class*="company-name"]'];
      locationSelectors = ['[data-testid="job-location"]', '[data-testid="jobLocation"]', '[data-testid*="location"]', '[class*="location"]'];
      descriptionSelectors = ['[data-testid="job-description"]', '[data-testid="jobDescription"]', '[data-testid="job-details"]', '.job-details__description', '[class*="job-description"]', '[id*="job-description"]'];
    } else if (source === "linkedin") {
      titleSelectors = ['.job-details-jobs-unified-top-card__job-title', '.jobs-unified-top-card__job-title', '.job-details-jobs-unified-top-card__job-title h1', "h1"];
      companySelectors = ['.job-details-jobs-unified-top-card__company-name', '.jobs-unified-top-card__company-name', 'a[href*="/company/"]'];
      locationSelectors = ['.job-details-jobs-unified-top-card__bullet', '.jobs-unified-top-card__bullet', '.job-details-jobs-unified-top-card__primary-description-container'];
      descriptionSelectors = ['.jobs-description__content', '.jobs-box__html-content', '#job-details', '.jobs-description-content__text', '.jobs-description', 'article'];
    } else if (source === "govt") {
      titleSelectors = ['[data-testid="job-title"]', 'h1.job-title', 'h1'];
      companySelectors = ['[data-testid="company-name"]', '[data-testid="employer"]', '.employer', '[class*="employer"]'];
      locationSelectors = ['[data-testid="job-location"]', '[data-testid="location"]', '.job-location', '[class*="location"]'];
      descriptionSelectors = ['[data-testid="job-description"]', '.job-description', '#job-description', '[class*="job-description"]', 'main article', 'main'];
    } else {
      titleSelectors = ["h1", '[class*="job-title"]', '[data-testid*="title"]'];
      companySelectors = ['[class*="company"]', '[data-testid*="company"]'];
      locationSelectors = ['[class*="location"]', '[data-testid*="location"]'];
      descriptionSelectors = ['[class*="job-description"]', '[id*="job-description"]', "article", "main"];
    }

    var title = oneLine(pickFirstLine(doc, titleSelectors) || jsonLd.title || metaContent(doc, ["og:title", "twitter:title"]) || (doc.title || ""));
    title = stripTitleSuffix(title);
    var company = oneLine(pickFirstLine(doc, companySelectors) || jsonLd.company || metaContent(doc, ["og:site_name"]));
    var locationText = oneLine(pickFirstLine(doc, locationSelectors) || jsonLd.location);
    var description = cleanText(pickText(doc, descriptionSelectors));

    if (!description || description.length < 80) {
      var generic = cleanText(pickText(doc, ["article", "main", '[role="main"]']));
      if (generic.length > description.length) description = generic;
    }
    if ((!description || description.length < 80) && jsonLd.description) {
      description = jsonLd.description;
    }
    if ((!description || description.length < 80) && doc.body) {
      description = cleanText(elementText(doc.body));
    }

    return {
      title: title,
      company: company,
      location: locationText,
      source: source,
      url: url,
      text: description,
      captured_at: new Date().toISOString()
    };
  }

  function formatFallback(payload) {
    return [
      "NZ JOB CAPTURE (paste into Discovery > Apply-link if needed)",
      "Source: " + (payload.source || "web"),
      "URL: " + (payload.url || ""),
      "Title: " + (payload.title || ""),
      "Company: " + (payload.company || ""),
      "Location: " + (payload.location || ""),
      "Captured: " + (payload.captured_at || ""),
      "----- JOB DESCRIPTION -----",
      payload.text || ""
    ].join("\n");
  }

  function showToast(message, ok) {
    try {
      var old = document.getElementById(TOAST_ID);
      if (old && old.parentNode) old.parentNode.removeChild(old);
      var el = document.createElement("div");
      el.id = TOAST_ID;
      el.style.cssText = "position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:420px;" +
        "background:" + (ok ? "#0f766e" : "#92400e") + ";color:#fff;padding:12px 14px;border-radius:8px;" +
        "font:13px/1.45 Arial,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.35);white-space:pre-wrap;";
      el.textContent = message;
      (document.body || document.documentElement).appendChild(el);
      setTimeout(function () {
        if (el.parentNode) el.parentNode.removeChild(el);
      }, 9000);
    } catch (e) {
      // Toast is best-effort; never block the capture result.
    }
  }

  function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return legacyCopy(text); });
      }
    } catch (e) {
      // Fall through to legacy copy.
    }
    return Promise.resolve(legacyCopy(text));
  }

  function legacyCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.style.cssText = "position:fixed;left:-9999px;top:0;";
      (document.body || document.documentElement).appendChild(ta);
      ta.select();
      var ok = document.execCommand && document.execCommand("copy");
      if (ta.parentNode) ta.parentNode.removeChild(ta);
      return !!ok;
    } catch (e) {
      return false;
    }
  }

  function sendCaptured(payload, options) {
    options = options || {};
    var endpoint = options.endpoint || INTAKE_URL;
    var timeoutMs = typeof options.timeoutMs === "number" ? options.timeoutMs : 2500;
    var fallbackText = formatFallback(payload);

    function useFallback(reason) {
      return copyText(fallbackText).then(function (copied) {
        var message = copied
          ? "Local intake server not reached (" + reason + ").\nStructured JD copied to clipboard - paste it in the app's Discovery > Apply-link box."
          : "Local intake server not reached (" + reason + ").\nCopy this JD manually from the page and paste it in Discovery > Apply-link.";
        showToast(message, false);
        return { sent: false, fallback: copied ? "clipboard" : "manual", reason: reason, payload: payload, fallback_text: fallbackText };
      });
    }

    if (typeof fetch !== "function") {
      return useFallback("fetch unavailable");
    }
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { try { controller.abort(); } catch (e) {} }, timeoutMs) : null;
    var request = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    };
    if (controller) request.signal = controller.signal;

    return fetch(endpoint, request).then(function (res) {
      if (timer) clearTimeout(timer);
      if (!res || !res.ok) {
        return useFallback("server status " + (res ? res.status : "unknown"));
      }
      return res.json().then(function (data) {
        showToast("Captured: " + (payload.title || "job listing") + "\nSent to the local NZ Jobs Toolkit" +
          (data && data.added ? " and added to the tracker." : "."), true);
        return { sent: true, endpoint: endpoint, response: data };
      }).catch(function () {
        showToast("Captured: " + (payload.title || "job listing") + "\nSent to the local NZ Jobs Toolkit.", true);
        return { sent: true, endpoint: endpoint, response: {} };
      });
    }).catch(function (err) {
      if (timer) clearTimeout(timer);
      return useFallback(String((err && err.message) || err || "network error"));
    });
  }

  function run() {
    var payload = extractJob(document, location);
    if (!payload.text || payload.text.trim().length < 20) {
      showToast("No job description text found on this page. Open a single job listing first.", false);
      return Promise.resolve({ sent: false, error: "no job description text found", payload: payload });
    }
    return sendCaptured(payload);
  }

  var api = {
    INTAKE_URL: INTAKE_URL,
    detectSource: detectSource,
    extractJob: extractJob,
    formatFallback: formatFallback,
    sendCaptured: sendCaptured,
    run: run,
    version: "1.0.0"
  };
  if (typeof window !== "undefined") {
    window.__nzJobHuntBookmarklet = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined" && !window.__NZ_JOB_HUNT_NO_AUTORUN && typeof document !== "undefined") {
    run();
  }
})();

/* The same transport header, body and footer for preview and public output. */
(function(root){'use strict';
 const markup="    <section class=\"panel\" aria-label=\"Odjezdy\">\n      <header class=\"head edu-output-header\">\n        <div class=\"identity edu-header-group\">\n          <span class=\"edu-app-icon\" data-edu-app-icon=\"transport\" aria-hidden=\"true\"></span>\n          <div><h1 class=\"edu-header-title\">Odjezdy</h1><div class=\"subtitle edu-header-meta\" id=\"station\"></div></div>\n        </div>\n        <div class=\"clock\"><div class=\"clock-time edu-header-title\" id=\"clock\">--:--</div><div class=\"clock-date edu-header-meta\" id=\"date\"></div></div>\n      </header>\n      <div class=\"body\">\n        <div class=\"table-header\"><span>Odjezd</span><span>Linka</span><span class=\"destination-heading\">Směr</span><span class=\"stop-heading\">Zastávka</span><span id=\"count-heading\">Za</span></div>\n        <div class=\"departures-viewport\" id=\"viewport\">\n          <div id=\"rows\"></div>\n        </div>\n      </div>\n      <footer class=\"footer\" data-edu-output-footer>\n        <span class=\"state\"><span class=\"dot\" id=\"dot\"></span><span id=\"status\" role=\"status\"></span><span id=\"status-short\" class=\"status-short\"></span></span>\n        <span class=\"footer-caption\" id=\"footer-caption\"></span>\n        <span id=\"pagination\" class=\"pagination edu-pagination-status\"></span>\n        <span class=\"updated\"><span id=\"updated\"></span><span id=\"updated-short\" class=\"updated-short\"></span></span>\n      </footer>\n      <nav id=\"transportPager\" class=\"edu-kiosk-pagination\" aria-label=\"Stránkování odjezdů\" hidden><button id=\"previous\" type=\"button\">← Předchozí</button><span id=\"page\" class=\"edu-pagination-status\" aria-live=\"polite\"></span><button id=\"next\" type=\"button\">Další →</button></nav>\n    </section>";
 function mount(host){
  if(!host)throw new Error('Chybí plocha pro jízdní řády.');
  const template=document.createElement('template');template.innerHTML=markup;
  host.replaceChildren(template.content);
  host.querySelector('.footer').append(host.querySelector('#transportPager'));
  return host.querySelector('.panel');
 }
 root.EduvizeTransportShell=Object.freeze({mount});
})(window);

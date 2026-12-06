/* GIELDA — przełącznik motywu jasny/ciemny.
   Zapisuje wybór w localStorage; domyślnie ciemny.
   Klasa .dark-forced na <html> wymusza ciemny niezależnie od prefers-color-scheme.
   Brak klasy + prefers-color-scheme: light → jasny motyw.
*/

(function () {
  const HTML = document.documentElement;
  const KEY = "gielda-theme";
  const DARK_CLASS = "dark-forced";

  function prefersDark() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  function load() {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved === "light") {
        HTML.classList.remove(DARK_CLASS);
      } else if (saved === "dark") {
        HTML.classList.add(DARK_CLASS);
      } else {
        if (!prefersDark()) HTML.classList.remove(DARK_CLASS);
        else HTML.classList.add(DARK_CLASS);
      }
    } catch (e) {
      if (!prefersDark()) HTML.classList.remove(DARK_CLASS);
    }
  }

  function toggle() {
    const isDark = HTML.classList.contains(DARK_CLASS);
    if (isDark) {
      HTML.classList.remove(DARK_CLASS);
      try { localStorage.setItem(KEY, "light"); } catch (e) {}
    } else {
      HTML.classList.add(DARK_CLASS);
      try { localStorage.setItem(KEY, "dark"); } catch (e) {}
    }
  }

  window.toggleTheme = toggle;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", load);
  } else {
    load();
  }

  try {
    window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", function (e) {
      const saved = localStorage.getItem(KEY);
      if (!saved) {
        if (!e.matches) HTML.classList.add(DARK_CLASS);
      }
    });
  } catch (e) {}
})();

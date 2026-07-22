(function () {
  function apply(theme) {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }

  function current() {
    var stored = localStorage.getItem("finda-theme");
    if (stored === "dark" || stored === "light") return stored;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  apply(current());

  window.toggleFindaTheme = function () {
    var next = document.documentElement.classList.contains("dark") ? "light" : "dark";
    localStorage.setItem("finda-theme", next);
    apply(next);
  };
})();

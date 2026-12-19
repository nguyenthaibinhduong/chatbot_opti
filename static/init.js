try {
  const savedScheme = localStorage.getItem("color-scheme");
  if (savedScheme === "light" || savedScheme === "dark") {
    document.querySelector('meta[name="color-scheme"]').content = savedScheme;
  }
  const savedLang = localStorage.getItem("opticare-lang");
  if (savedLang === "en" || savedLang === "vi") {
    document.documentElement.lang = savedLang;
  }
} catch (_) {}

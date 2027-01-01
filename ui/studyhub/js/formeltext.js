// =====================================================
// Hoch- und Tiefstellung in Formeln, wie Claude sie als Text schreibt: e^{x·ln a}, (2x − 5)^4, K_0, lim_{x→0}.
// Erwartet fertig maskiertes HTML (nach esc()) und ergänzt nur <sup> und <sub>; <code> bleibt unberührt.
// Gemeinsam für die App (index.html) und das Klausurfenster (klausur.html).
// =====================================================

const formelText = (() => {
  // Nur eindeutige Schreibweisen: Zahl oder einzelner Buchstabe, sonst geschweifte Klammern. Dateinamen wie a_teil bleiben so.
  // Ohne Lookbehind geschrieben, das kennt WebKit erst ab macOS 13.3.
  const REGELN = [
    [/\^\{([^{}]+)\}/gu, "<sup>$1</sup>"],
    [/([\p{L}\d)\]])_\{([^{}]+)\}/gu, "$1<sub>$2</sub>"],
    [/([\p{L}\d)\]])\^([-−+]?\d+|[-−+]?\p{L}(?!\p{L}))/gu, "$1<sup>$2</sup>"],
    [/(^|[^\p{L}\d_])(\p{L})_(\d+|\p{L})(?![\p{L}\d_])/gu, "$1$2<sub>$3</sub>"],
  ];
  return (html) => String(html ?? "").split(/(<code>.*?<\/code>)/s)
    .map((teil) => (teil.startsWith("<code>") ? teil : REGELN.reduce((t, [muster, ersatz]) => t.replace(muster, ersatz), teil)))
    .join("");
})();

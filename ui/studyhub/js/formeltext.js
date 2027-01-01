// =====================================================
// Hoch- und Tiefstellung in Formeln, wie Claude sie als Text schreibt: e^{x·ln a}, (2x − 5)^4, K_0, lim_{x→0}.
// Erwartet fertig maskiertes HTML (nach esc()) und ergänzt nur <sup> und <sub>; <code> bleibt unberührt.
// Gemeinsam für die App (index.html) und das Klausurfenster (klausur.html).
// =====================================================

const formelText = (() => {
  // Nur eindeutige Schreibweisen: Zahl (auch 0,5), einzelner Buchstabe, Klammern, übliche Indizes wie P_max oder f_xy.
  // Dateinamen wie a_teil oder Q&A_0712 bleiben so. e^2x bleibt roh, weil e²·x und e hoch 2x gemeint sein kann.
  // Ohne Lookbehind geschrieben, das kennt WebKit erst ab macOS 13.3.
  const ZAHL = "\\d+(?:[.,]\\d+)?";
  const REGELN = [
    [/\^\{([^{}]+)\}/gu, "<sup>$1</sup>"],
    [/([\p{L}\d)\]])_\{([^{}]+)\}/gu, "$1<sub>$2</sub>"],
    [/([fgh])\^(\((?:n|\d)\))/gu, "$1<sup>$2</sup>"], // n-te Ableitung, keine Potenz: Klammern bleiben
    [/([\p{L}\d)\]])\^\(((?:[^()<>]|\([^()<>]*\))+)\)/gu, "$1<sup>$2</sup>"],
    [new RegExp(`(^|[^\\p{L}])e\\^([-−]${ZAHL}\\p{L}|\\d+[.,]\\d+\\p{L})(?!\\p{L})`, "gu"), "$1e<sup>$2</sup>"],
    [new RegExp(`(^|[^\\p{L}])e\\^(?=\\d+\\p{L})`, "gu"), "$1e\u0000"],
    [new RegExp(`([\\p{L}\\d)\\]])\\^([-−+]?${ZAHL}|[-−+]?\\p{L}(?!\\p{L}))`, "gu"), "$1<sup>$2</sup>"],
    [/\u0000/g, "^"],
    [/(^|&(?:lt|gt|quot|#39);|[^\p{L}\d_;]\d*|^\d+|[\p{Script=Greek}₀-₉ₐ-ₜ])(\p{L})_(\d{1,3}|\p{L}|[xyz]{2,3}|max|min|opt|ges|var|fix)(?![\p{L}\d_]|\.\p{L})/gu, "$1$2<sub>$3</sub>"],
  ];
  return (html) => String(html ?? "").split(/(<code>.*?<\/code>)/s)
    .map((teil) => (teil.startsWith("<code>") ? teil : REGELN.reduce((t, [muster, ersatz]) => t.replace(muster, ersatz), teil)))
    .join("");
})();

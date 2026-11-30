"""QR-Codes als SVG: WLAN-Zugang und Adressen."""
import functools

import segno


@functools.lru_cache(maxsize=64)
def svg(text, error="m"):
    # encoding='utf-8' erzwingen: sonst wählt segno ISO-8859-1, und manche
    # Handys zeigen dann 'WÃ¼rzbach' statt 'Würzbach'.
    q = segno.make(text, error=error, encoding="utf-8", micro=False)
    s = q.svg_inline(scale=1, border=2, dark="#111")
    w = q.symbol_size(scale=1, border=2)[0]
    # feste Pixelgröße entfernen -> skaliert per CSS
    s = s.replace(f'width="{w}" height="{w}"', f'viewBox="0 0 {w} {w}" preserveAspectRatio="xMidYMid meet"', 1)
    return s


def wifi_text(ssid, password):
    def esc(x):
        return "".join("\\" + c if c in '\\;,:"' else c for c in x)
    return f"WIFI:T:WPA;S:{esc(ssid)};P:{esc(password)};;"

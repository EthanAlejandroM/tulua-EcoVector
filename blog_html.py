"""Limpieza del HTML que escribe Control de riesgo en el editor del blog.

El editor del navegador produce HTML, y ese HTML se muestra luego a todos los
usuarios. Si se guardara tal cual, alguien podría colar un <script> o un
onclick="..." (XSS). Por eso se reconstruye el HTML dejando SOLO una lista
blanca de etiquetas de formato y, en los enlaces, solo href http/https/mailto.
"""
from html import escape
from html.parser import HTMLParser

# etiqueta del editor -> etiqueta que se guarda
PERMITIDAS = {
    "p": "p", "div": "p", "br": "br",
    "strong": "strong", "b": "strong", "em": "em", "i": "em", "u": "u",
    "s": "s", "strike": "s",
    "ul": "ul", "ol": "ol", "li": "li",
    "h2": "h2", "h3": "h3", "blockquote": "blockquote", "a": "a",
}
VACIAS = {"br"}
# Contenido que se descarta por completo (no solo la etiqueta)
DESCARTAR = {"script", "style", "iframe", "object", "embed", "template", "noscript", "svg", "math", "head", "title"}
ESQUEMAS = ("http://", "https://", "mailto:")


class _Limpiador(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.salida = []
        self.abiertas = []      # pila de etiquetas abiertas (ya traducidas)
        self.saltando = 0       # >0 mientras estamos dentro de <script> etc.

    def handle_starttag(self, tag, attrs):
        if tag in DESCARTAR:
            self.saltando += 1
            return
        if self.saltando or tag not in PERMITIDAS:
            return
        t = PERMITIDAS[tag]
        if t in VACIAS:
            self.salida.append(f"<{t}>")
            return
        if t == "a":
            href = (dict(attrs).get("href") or "").strip()
            if not href.lower().startswith(ESQUEMAS):
                self.abiertas.append(None)  # enlace inválido: se deja solo el texto
                return
            self.salida.append(f'<a href="{escape(href, quote=True)}" target="_blank" rel="noopener noreferrer nofollow">')
        else:
            self.salida.append(f"<{t}>")
        self.abiertas.append(t)

    def handle_startendtag(self, tag, attrs):
        if not self.saltando and PERMITIDAS.get(tag) == "br":
            self.salida.append("<br>")

    def handle_endtag(self, tag):
        if tag in DESCARTAR:
            self.saltando = max(0, self.saltando - 1)
            return
        if self.saltando or tag not in PERMITIDAS or PERMITIDAS[tag] in VACIAS:
            return
        t = PERMITIDAS[tag]
        if tag == "a":
            t = "a"
        # cerrar hasta la etiqueta correspondiente (si está abierta)
        if t in self.abiertas or (tag == "a" and None in self.abiertas):
            while self.abiertas:
                arriba = self.abiertas.pop()
                if arriba:
                    self.salida.append(f"</{arriba}>")
                if arriba == t or (tag == "a" and arriba is None):
                    break

    def handle_data(self, data):
        if not self.saltando:
            self.salida.append(escape(data, quote=False))

    def resultado(self):
        while self.abiertas:
            t = self.abiertas.pop()
            if t:
                self.salida.append(f"</{t}>")
        return "".join(self.salida)


def limpiar_html(html: str) -> str:
    p = _Limpiador()
    p.feed(html or "")
    p.close()
    return p.resultado().strip()


def texto_plano(html: str) -> str:
    """Solo el texto (para validar que el contenido no esté vacío)."""
    class _T(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.partes = []

        def handle_data(self, d):
            self.partes.append(d)

    t = _T()
    t.feed(html or "")
    t.close()
    return " ".join("".join(t.partes).split())

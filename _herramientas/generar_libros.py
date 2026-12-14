#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EPIC · Generador de fichas de libros.

Uso (desde la raíz del repositorio):
  python3 _herramientas/generar_libros.py            # genera todo
  python3 _herramientas/generar_libros.py --comprobar  # solo valida, no escribe

Lee libros/_datos/<slug>.json y escribe:
  libros/<slug>/index.html, <slug>.bib, <slug>.ris   (ficha y citas descargables)
  libros/index.html y en/books/index.html            (catálogo; solo libros con "publicar": true)
  libros.json                                         (catálogo en JSON)
  sitemap.xml                                         (solo el bloque entre las marcas libros:inicio / libros:fin)

Un libro con "publicar": false se genera con noindex y queda fuera del catálogo, del sitemap y de libros.json.
Necesita la librería "segno" (la misma que ya usa certificado.py) para el código QR.
"""
import argparse, datetime, hashlib, html, json, os, re, sys

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITIO = "https://editorialepic.com"
LIBROS = os.path.join(RAIZ, "libros")
DATOS = os.path.join(LIBROS, "_datos")
PENDIENTE = "PENDIENTE"

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
IDIOMAS = {"es": "Español", "en": "English"}

LICENCIAS = {
    "CC-BY-4.0": {
        "corto": "CC BY 4.0",
        "nombre": "Creative Commons Atribución 4.0 Internacional",
        "url": "https://creativecommons.org/licenses/by/4.0/",
        "url_es": "https://creativecommons.org/licenses/by/4.0/deed.es",
        "reuso": "Puedes copiar, redistribuir, adaptar y reutilizar esta obra, incluso con fines comerciales, "
                 "siempre que des crédito a los autores y a EPIC, incluyas un enlace a la licencia e indiques "
                 "si hiciste cambios.",
    },
    "CC-BY-NC-ND-4.0": {
        "corto": "CC BY-NC-ND 4.0",
        "nombre": "Creative Commons Atribución-NoComercial-SinDerivadas 4.0 Internacional",
        "url": "https://creativecommons.org/licenses/by-nc-nd/4.0/",
        "url_es": "https://creativecommons.org/licenses/by-nc-nd/4.0/deed.es",
        "reuso": "Puedes copiar y redistribuir esta obra en cualquier medio o formato, dando crédito a los "
                 "autores y a EPIC e incluyendo un enlace a la licencia, siempre que no sea con fines "
                 "comerciales y sin modificarla.",
    },
}

esc = lambda s: html.escape(str(s), quote=True)


# ───────────────────────── utilidades ─────────────────────────

def cargar(ruta):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)


def recorrer(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from recorrer(v)
    elif isinstance(x, list):
        for v in x:
            yield from recorrer(v)
    else:
        yield x


def fecha_larga(iso):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(iso or ""))
    if not m:
        return str(iso or "")
    return f"{int(m.group(3))} de {MESES[int(m.group(2)) - 1]} de {m.group(1)}"


def tamano_legible(n):
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} MB".replace(".", ",")
    if n >= 1_000:
        return f"{n / 1_000:.0f} KB"
    return f"{n} B"


def sha256_de(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def isbn13_ok(isbn):
    d = re.sub(r"[\s-]", "", str(isbn))
    if not re.fullmatch(r"97[89]\d{10}", d):
        return False
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(d[:12]))
    return (10 - total % 10) % 10 == int(d[12])


def orcid_ok(o):
    if not re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", str(o)):
        return False
    d = str(o).replace("-", "")
    total = 0
    for c in d[:15]:
        total = (total + int(c)) * 2
    r = (12 - total % 11) % 11
    return d[15] == ("X" if r == 10 else str(r))


def limpiar_doi(doi):
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", str(doi or "").strip(), flags=re.I)


def pendiente(v):
    return isinstance(v, str) and v.strip().upper().startswith(PENDIENTE)


def presente(v):
    """Hay un dato real: no vacío y no marcado como pendiente."""
    return v not in (None, "", [], {}) and not pendiente(v)


# ───────────────────────── normalización y validación ─────────────────────────

def normalizar(l):
    l = json.loads(json.dumps(l))  # copia profunda
    l.setdefault("publicar", False)
    l.setdefault("idioma", "es")
    l.setdefault("tipo", "Libro")
    l.setdefault("coleccion", "Libros EPIC")
    l.setdefault("ciudad", "Jipijapa, Ecuador")
    l.setdefault("editorial", "EPIC")
    l.setdefault("licencia", "CC-BY-4.0")
    l.setdefault("autores", [])
    l.setdefault("resumen", {})
    l.setdefault("palabras_clave", {})
    arch = l.setdefault("archivo", {})
    arch.setdefault("formato", "PDF")
    if "nombre" not in arch and presente(l.get("isbn")):
        arch["nombre"] = f"{l['isbn']}.pdf"
    l["doi"] = limpiar_doi(l.get("doi"))
    if not l.get("portada"):
        l["portada"] = ""
    return l


def validar(l, archivo_real):
    """Devuelve (errores, avisos). Con publicar=true los errores impiden generar."""
    err, av = [], []
    publicar = bool(l.get("publicar"))
    grave = err if publicar else av

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(l.get("slug", ""))):
        err.append("slug inválido (usa minúsculas, números y guiones)")
    if l.get("idioma") not in IDIOMAS:
        err.append('idioma debe ser "es" o "en"')
    if l.get("licencia") not in LICENCIAS:
        err.append("licencia desconocida: usa " + " o ".join(LICENCIAS))
    for campo in ("titulo", "anio", "fecha_publicacion", "paginas", "isbn"):
        if not presente(l.get(campo)):
            grave.append(f"falta {campo}")
    if presente(l.get("isbn")) and not isbn13_ok(l["isbn"]):
        grave.append("el ISBN no es válido (dígito de control incorrecto)")
    if presente(l.get("fecha_publicacion")) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(l["fecha_publicacion"])):
        grave.append("fecha_publicacion debe ser AAAA-MM-DD")
    if l.get("doi") and not re.fullmatch(r"10\.\d{4,9}/\S+", l["doi"]):
        grave.append("el DOI no tiene formato válido (10.XXXX/...)")
    if not l["autores"]:
        grave.append("falta al menos un autor")
    for i, a in enumerate(l["autores"], 1):
        for campo in ("nombres", "apellidos"):
            if not presente(a.get(campo)):
                grave.append(f"autor {i}: falta {campo}")
        if a.get("orcid") and presente(a["orcid"]) and not orcid_ok(a["orcid"]):
            grave.append(f"autor {i}: el ORCID no es válido")
    idioma = l.get("idioma", "es")
    if not presente(l["resumen"].get(idioma)):
        grave.append(f"falta el resumen en {idioma}")
    if not presente(l["palabras_clave"].get(idioma)):
        grave.append(f"faltan las palabras clave en {idioma}")

    a = l["archivo"]
    for campo in ("bytes", "sha256"):
        if not presente(a.get(campo)):
            grave.append(f"falta archivo.{campo}")
    if presente(a.get("sha256")) and not re.fullmatch(r"[0-9a-f]{64}", str(a["sha256"])):
        grave.append("archivo.sha256 debe tener 64 caracteres hexadecimales en minúscula")
    if archivo_real and os.path.isfile(archivo_real):
        if presente(a.get("sha256")) and sha256_de(archivo_real) != a["sha256"]:
            grave.append("el SHA-256 del JSON no coincide con el archivo real")
        if presente(a.get("bytes")) and os.path.getsize(archivo_real) != int(a["bytes"]):
            grave.append("el tamaño del JSON no coincide con el archivo real")
    else:
        grave.append(f"no existe el archivo {os.path.relpath(archivo_real, RAIZ) if archivo_real else '?'}")
    if presente(l.get("isbn")) and a.get("nombre") != f"{l['isbn']}.pdf":
        av.append(f"el PDF debería llamarse {l['isbn']}.pdf")
    if l.get("portada"):
        if not os.path.isfile(os.path.join(LIBROS, l["slug"], l["portada"])):
            grave.append(f"no existe la portada {l['portada']}")
    else:
        av.append("sin portada: se mostrará el logo de EPIC")

    quedan = [v for v in recorrer(l) if pendiente(v)]
    if quedan:
        (err if publicar else av).append(f"quedan {len(quedan)} campos marcados {PENDIENTE}")
    if not presente(l.get("doi")):
        av.append("sin DOI: la ficha mostrará «DOI en trámite»")
    return err, av


# ───────────────────────── citas ─────────────────────────

def iniciales(nombres):
    partes = []
    for palabra in str(nombres).split():
        sub = [p for p in palabra.split("-") if p]
        partes.append("-".join(p[0].upper() + "." for p in sub))
    return " ".join(partes)


def autor_apa(a):
    return f"{a['apellidos']}, {iniciales(a['nombres'])}"


def autores_apa(autores):
    n = [autor_apa(a) for a in autores]
    if len(n) == 1:
        return n[0]
    if len(n) <= 20:
        return ", ".join(n[:-1]) + ", & " + n[-1]
    return ", ".join(n[:19]) + ", . . . " + n[-1]


def titulo_completo(l):
    t = str(l["titulo"]).strip()
    s = str(l.get("subtitulo") or "").strip()
    if not presente(s):
        return t
    return t + (" " if t[-1] in ".?!:" else ": ") + s


def doi_url(l):
    return f"https://doi.org/{l['doi']}" if l["doi"] else ""


def url_ficha(l):
    return f"{SITIO}/libros/{l['slug']}/"


def url_pdf(l):
    return f"{SITIO}/libros/{l['slug']}/{l['archivo']['nombre']}"


def cita_apa(l):
    """(html, texto plano). APA 7, libro con editorial; con DOI se usa el DOI, si no la URL de la ficha."""
    ed = l.get("edicion")
    ed_txt = ""
    if isinstance(ed, int) and ed > 1:
        ed_txt = f" ({ed}.ª ed.)" if l["idioma"] == "es" else f" ({ed}{'nd' if ed == 2 else 'rd' if ed == 3 else 'th'} ed.)"
    enlace = doi_url(l) or url_ficha(l)
    autores = autores_apa(l["autores"])
    punto = "" if autores.endswith(".") else "."
    base = f"{autores}{punto} ({l['anio']}). "
    tit = titulo_completo(l)
    cola = f"{ed_txt}. {l['editorial']}. {enlace}" if ed_txt else f". {l['editorial']}. {enlace}"
    texto = f"{base}{tit}{cola}"
    h = f"{esc(base)}<em>{esc(tit)}</em>{esc(cola)}"
    return h, texto


def bibtex(l):
    clave = re.sub(r"[^A-Za-z0-9]", "", l["autores"][0]["apellidos"].split()[0]) + str(l["anio"])
    campos = [
        ("author", " and ".join(f"{a['apellidos']}, {a['nombres']}" for a in l["autores"])),
        ("title", titulo_completo(l)),
        ("publisher", l["editorial"]),
        ("address", l["ciudad"]),
        ("year", l["anio"]),
        ("isbn", l["isbn"]),
        ("doi", l["doi"]),
        ("url", doi_url(l) or url_ficha(l)),
        ("language", {"es": "spanish", "en": "english"}[l["idioma"]]),
        ("edition", l.get("edicion") if isinstance(l.get("edicion"), int) else ""),
        ("note", f"{LICENCIAS[l['licencia']]['corto']}; {SITIO}/libros/{l['slug']}/"),
    ]
    cuerpo = ",\n".join(f"  {k} = {{{str(v).replace('{', '').replace('}', '')}}}" for k, v in campos if v not in ("", None))
    return f"@book{{{clave},\n{cuerpo}\n}}\n"


def ris(l):
    f = l["fecha_publicacion"].replace("-", "/") if presente(l.get("fecha_publicacion")) else str(l["anio"])
    lineas = ["TY  - BOOK"]
    lineas += [f"AU  - {a['apellidos']}, {a['nombres']}" for a in l["autores"]]
    lineas += [f"TI  - {titulo_completo(l)}", f"PY  - {l['anio']}", f"DA  - {f}",
               f"PB  - {l['editorial']}", f"CY  - {l['ciudad']}", f"SN  - {l['isbn']}",
               f"LA  - {l['idioma']}"]
    if l["doi"]:
        lineas.append(f"DO  - {l['doi']}")
    lineas.append(f"UR  - {doi_url(l) or url_ficha(l)}")
    res = l["resumen"].get(l["idioma"])
    if presente(res):
        lineas.append("AB  - " + " ".join(str(res).split()))
    lineas += [f"KW  - {k}" for k in l["palabras_clave"].get(l["idioma"], [])]
    lineas.append("ER  - ")
    return "\r\n".join(lineas) + "\r\n"


# ───────────────────────── QR local ─────────────────────────

def qr_svg(url, etiqueta):
    try:
        import segno
    except ImportError:
        sys.exit('Falta la librería "segno" para el código QR. Instala con: pip install --user segno')
    matriz = [list(fila) for fila in segno.make(url, error="m", micro=False).matrix]
    n, borde = len(matriz), 2
    ruta = []
    for y, fila in enumerate(matriz):
        x = 0
        while x < n:
            if fila[x]:
                ini = x
                while x < n and fila[x]:
                    x += 1
                ruta.append(f"M{ini + borde} {y + borde}h{x - ini}v1h-{x - ini}z")
            else:
                x += 1
    tam = n + 2 * borde
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {tam} {tam}" role="img" '
            f'aria-label="{esc(etiqueta)}" shape-rendering="crispEdges">'
            f'<rect width="{tam}" height="{tam}" fill="#fff"/><path fill="#1B2A49" d="{"".join(ruta)}"/></svg>')


# ───────────────────────── plantilla común ─────────────────────────

T = {
    "es": {
        "lang": "es", "locale": "es_EC", "skip": "Saltar al contenido", "nav_label": "Principal",
        "home": "/", "otro_idioma": ("EN", "en", "English"),
        "nav": [("Nosotros", "/#nosotros"), ("Servicios", "/#servicios"), ("Proceso", "/#coedicion"),
                ("Libros", "/libros/"), ("Políticas", "/politicas-editoriales/"),
                ("Consejo Editorial", "/consejo-editorial/"), ("Contacto", "/#contacto")],
        "docs": "Documentos",
        "docs_links": [("Políticas editoriales", "/politicas-editoriales/"),
                       ("Condiciones del servicio", "/politicas-editoriales/#tarifa"),
                       ("Política de revisión por pares", "/politicas-editoriales/#revision"),
                       ("Quejas y datos personales", "/politicas-editoriales/#quejas"),
                       ("Consejo Editorial", "/consejo-editorial/"), ("Verificar certificado", "/verificar/")],
        "contacto": "Contacto", "derechos": "Todos los derechos reservados.",
    },
    "en": {
        "lang": "en", "locale": "en_US", "skip": "Skip to content", "nav_label": "Main",
        "home": "/en/", "otro_idioma": ("ES", "es", "Español"),
        "nav": [("About", "/en/#about"), ("Services", "/en/#services"), ("Process", "/en/#process"),
                ("Books", "/en/books/"), ("Policies", "/en/editorial-policies/"),
                ("Editorial Board", "/en/editorial-board/"), ("Contact", "/en/#contact")],
        "docs": "Documents",
        "docs_links": [("Editorial policies", "/en/editorial-policies/"),
                       ("Terms of service", "/en/editorial-policies/#terms"),
                       ("Peer review policy", "/en/editorial-policies/#peer-review"),
                       ("Complaints and personal data", "/en/editorial-policies/#complaints"),
                       ("Editorial Board", "/en/editorial-board/"), ("Verify certificate", "/en/verify/")],
        "contacto": "Contact", "derechos": "All rights reserved.",
    },
}
LOGO_ALT = "EPIC, Ediciones, Publicaciones e Investigaciones Científicas"


def cabeza(lang, titulo, desc, canonical, robots, extra="", og_tipo="website", imagen=None):
    t = T[lang]
    imagen = imagen or f"{SITIO}/assets/img/og-image.png"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo)} | EPIC</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{og_tipo}">
<meta property="og:site_name" content="EPIC">
<meta property="og:locale" content="{t['locale']}">
<meta property="og:title" content="{esc(titulo)} | EPIC">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{esc(imagen)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(titulo)} | EPIC">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{esc(imagen)}">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/img/favicon-32.png">
<link rel="apple-touch-icon" href="/assets/img/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Playfair+Display:wght@600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/css/site.css">
{extra}</head>
<body>
"""


def navegacion(lang, ruta_otro_idioma, actual="Libros"):
    t = T[lang]
    actual_attr = ' aria-current="page"'
    items = "\n".join(
        f'      <li><a href="{h}"{actual_attr if n == actual else ""}>{n}</a></li>' for n, h in t["nav"])
    sigla, cod, nombre = t["otro_idioma"]
    propio = "ES" if lang == "es" else "EN"
    aria_propio = "Español (idioma actual)" if lang == "es" else "English (current language)"
    otro = f'<a href="{ruta_otro_idioma}" hreflang="{cod}" lang="{cod}" aria-label="{nombre}">{sigla}</a>'
    propio_h = f'<span aria-label="{aria_propio}">{propio}</span>'
    selector = propio_h + otro if lang == "es" else otro + propio_h
    return f"""<a class="saltar" href="#contenido">{t['skip']}</a>
<nav class="nav" aria-label="{t['nav_label']}">
  <div class="wrap">
    <a class="marca" href="{t['home']}"><img src="/assets/img/logo-color.png" alt="{LOGO_ALT}" width="900" height="288"></a>
    <ul>
{items}
      <li class="idioma">{selector}</li>
    </ul>
  </div>
</nav>

"""


def pie(lang):
    t = T[lang]
    enl = "\n".join(f'        <li><a href="{h}">{n}</a></li>' for n, h in t["docs_links"])
    return f"""<footer class="pie">
  <div class="wrap">
    <div>
      <img src="/assets/img/logo-blanco.png" alt="{LOGO_ALT}" width="900" height="290">
      <p>EPICEC S.A.S. · Ediciones, Publicaciones e Investigaciones Científicas</p>
      <p>RUC 1391940129001 · Ecuador</p>
    </div>
    <div>
      <h4>{t['docs']}</h4>
      <ul>
{enl}
      </ul>
    </div>
    <div>
      <h4>{t['contacto']}</h4>
      <p><a href="mailto:contacto@editorialepic.com">contacto@editorialepic.com</a></p>
    </div>
  </div>
  <div class="legal"><div class="wrap">&copy; 2026 EPICEC S.A.S. {t['derechos']}</div></div>
</footer>
"""


# ───────────────────────── ficha ─────────────────────────

def nombre_autor(a):
    return f"{a['nombres']} {a['apellidos']}"


def orcid_link(o, etiqueta):
    return (f'<a class="orcid" href="https://orcid.org/{esc(o)}" rel="noopener" '
            f'aria-label="ORCID de {esc(etiqueta)}: {esc(o)}"><span class="orcid-id" aria-hidden="true">iD</span>'
            f'<span>{esc(o)}</span></a>')


def descripcion_corta(l):
    r = l["resumen"].get(l["idioma"]) or next((v for v in l["resumen"].values() if presente(v)), "")
    r = " ".join(str(r).split())
    if len(r) <= 160:
        return r
    return r[:157].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def meta_busquedores(l):
    f = l["fecha_publicacion"] if presente(l.get("fecha_publicacion")) else str(l["anio"])
    lic = LICENCIAS[l["licencia"]]
    idioma = l["idioma"]
    claves = l["palabras_clave"].get(idioma, [])
    resumen = " ".join(str(l["resumen"].get(idioma, "")).split())
    m = []
    add = lambda n, v, attr="name": m.append(f'<meta {attr}="{n}" content="{esc(v)}">') if v not in ("", None) else None

    m.append("<!-- Google Scholar -->")
    add("citation_title", titulo_completo(l))
    for a in l["autores"]:
        add("citation_author", f"{a['apellidos']}, {a['nombres']}")
        if presente(a.get("afiliacion")):
            add("citation_author_institution", a["afiliacion"])
        if presente(a.get("orcid")):
            add("citation_author_orcid", f"https://orcid.org/{a['orcid']}")
    add("citation_publication_date", f.replace("-", "/"))
    add("citation_publisher", l["editorial"])
    add("citation_isbn", l["isbn"])
    add("citation_language", idioma)
    add("citation_pdf_url", url_pdf(l))
    add("citation_doi", l["doi"])
    add("citation_abstract_html_url", url_ficha(l))
    if claves:
        add("citation_keywords", "; ".join(claves))
    m.append("<!-- Dublin Core -->")
    m.append('<link rel="schema.DC" href="http://purl.org/dc/elements/1.1/">')
    add("DC.title", titulo_completo(l))
    for a in l["autores"]:
        add("DC.creator", f"{a['apellidos']}, {a['nombres']}")
    add("DC.publisher", l["editorial"])
    add("DC.date", f)
    add("DC.type", "Text")
    add("DC.format", "application/pdf")
    add("DC.identifier", f"urn:isbn:{l['isbn']}")
    if l["doi"]:
        add("DC.identifier", f"doi:{l['doi']}")
    add("DC.language", idioma)
    add("DC.rights", lic["url"])
    add("DC.description", resumen)
    for k in claves:
        add("DC.subject", k)
    m.append("<!-- Open Graph (libro) -->")
    add("book:isbn", l["isbn"], "property")
    add("book:release_date", f, "property")
    for a in l["autores"]:
        add("book:author", nombre_autor(a), "property")
    for k in claves:
        add("book:tag", k, "property")
    return "\n".join(m) + "\n"


def json_ld(l):
    lic = LICENCIAS[l["licencia"]]
    f = l["fecha_publicacion"] if presente(l.get("fecha_publicacion")) else str(l["anio"])
    autores = []
    for a in l["autores"]:
        p = {"@type": "Person", "name": nombre_autor(a), "givenName": a["nombres"], "familyName": a["apellidos"]}
        if presente(a.get("orcid")):
            p["@id"] = f"https://orcid.org/{a['orcid']}"
            p["sameAs"] = f"https://orcid.org/{a['orcid']}"
        if presente(a.get("afiliacion")):
            p["affiliation"] = {"@type": "Organization", "name": a["afiliacion"]}
        autores.append(p)
    d = {
        "@context": "https://schema.org",
        "@type": "Book",
        "@id": url_ficha(l) + "#libro",
        "url": url_ficha(l),
        "name": titulo_completo(l),
        "isbn": re.sub(r"[\s-]", "", l["isbn"]),
        "author": autores,
        "publisher": {"@type": "Organization", "name": l["editorial"], "url": SITIO + "/"},
        "inLanguage": l["idioma"],
        "license": lic["url"],
        "isAccessibleForFree": True,
        "datePublished": f,
        "bookFormat": "https://schema.org/EBook",
        "abstract": " ".join(str(l["resumen"].get(l["idioma"], "")).split()),
        "keywords": ", ".join(l["palabras_clave"].get(l["idioma"], [])),
        "isPartOf": {"@type": "BookSeries", "name": l["coleccion"]},
        "encoding": {"@type": "MediaObject", "contentUrl": url_pdf(l), "encodingFormat": "application/pdf",
                     "contentSize": f"{l['archivo']['bytes']} B", "sha256": l["archivo"]["sha256"]},
    }
    if l["doi"]:
        d["identifier"] = {"@type": "PropertyValue", "propertyID": "DOI", "value": l["doi"], "url": doi_url(l)}
        d["sameAs"] = [doi_url(l)] + ([l["zenodo"]] if presente(l.get("zenodo")) else [])
    elif presente(l.get("zenodo")):
        d["sameAs"] = [l["zenodo"]]
    if isinstance(l.get("edicion"), int):
        d["bookEdition"] = str(l["edicion"])
    elif presente(l.get("edicion")):
        d["bookEdition"] = l["edicion"]
    if presente(l.get("paginas")):
        d["numberOfPages"] = int(l["paginas"])
    if l.get("portada"):
        d["image"] = f"{SITIO}/libros/{l['slug']}/{l['portada']}"
    d = {k: v for k, v in d.items() if v not in ("", None)}
    txt = json.dumps(d, ensure_ascii=False, indent=2)
    return txt.replace("<", "\\u003c")


def ordinal_edicion(e):
    if isinstance(e, int):
        return f"{e}.ª edición"
    return str(e)


def seccion_resumen(l):
    r, k = l["resumen"], l["palabras_clave"]
    langs = [c for c in ("es", "en") if presente(r.get(c))]
    # el idioma del libro va primero y es el que se muestra al cargar
    langs.sort(key=lambda c: c != l["idioma"])
    titulos = {"es": ("Resumen", "Palabras clave"), "en": ("Abstract", "Keywords")}
    bloques = []
    for c in langs:
        h2, kw = titulos[c]
        items = "".join(f"<li>{esc(x)}</li>" for x in k.get(c, []))
        kws = f'\n        <h3 class="sub">{kw}</h3>\n        <ul class="claves">{items}</ul>' if items else ""
        parrafos = "\n        ".join(f"<p>{esc(p)}</p>" for p in re.split(r"\n\s*\n", str(r[c]).strip()))
        bloques.append(f"""      <div class="idioma-bloque" lang="{c}" id="resumen-{c}">
        <h2 id="h-resumen-{c}">{h2}</h2>
        {parrafos}{kws}
      </div>""")
    selector = ""
    if len(langs) > 1:
        botones = "".join(
            f'<button type="button" data-idioma="{c}" lang="{c}" aria-pressed="{"true" if i == 0 else "false"}">{IDIOMAS[c]}</button>'
            for i, c in enumerate(langs))
        selector = (f'      <div class="selector" id="selector-idioma" role="group" '
                    f'aria-label="Idioma del resumen" hidden>{botones}</div>\n')
    return selector + "\n".join(bloques)


def render_ficha(l):
    lic = LICENCIAS[l["licencia"]]
    idioma = l["idioma"]
    canonical = url_ficha(l)
    titulo = titulo_completo(l)
    portada = l.get("portada")
    img_portada = f"{SITIO}/libros/{l['slug']}/{portada}" if portada else None
    robots = "index, follow" if l["publicar"] else "noindex, nofollow"
    cita_h, cita_t = cita_apa(l)
    a = l["archivo"]
    tam = tamano_legible(a["bytes"]) if presente(a.get("bytes")) else "—"
    descarga = f"{esc(a['nombre'])}"
    autores_cab = ", ".join(
        f'<span class="autor-nombre">{esc(nombre_autor(x))}</span>' for x in l["autores"])
    autores_cab = autores_cab.replace("</span>, <span", "</span><span class=\"coma\">,</span> <span")

    # autores (tarjetas)
    tarjetas = []
    for x in l["autores"]:
        lineas = []
        if presente(x.get("afiliacion")):
            lineas.append(f"<p>{esc(x['afiliacion'])}</p>")
        if presente(x.get("pais")):
            lineas.append(f"<p>{esc(x['pais'])}</p>")
        if presente(x.get("orcid")):
            lineas.append(f"<p>{orcid_link(x['orcid'], nombre_autor(x))}</p>")
        if presente(x.get("correo")):
            lineas.append(f'<p><a href="mailto:{esc(x["correo"])}">{esc(x["correo"])}</a></p>')
        tarjetas.append(f'      <li class="autor"><h3>{esc(nombre_autor(x))}</h3>{"".join(lineas)}</li>')
    autores_html = "\n".join(tarjetas)

    # datos
    filas = [("ISBN", esc(l["isbn"]))]
    if l["doi"]:
        filas.append(("DOI", f'<a href="{esc(doi_url(l))}" rel="noopener">{esc(doi_url(l))}</a>'))
    else:
        filas.append(("DOI", '<span class="tramite">DOI en trámite</span>'))
    if presente(l.get("zenodo")):
        filas.append(("Registro en Zenodo", f'<a href="{esc(l["zenodo"])}" rel="noopener">{esc(l["zenodo"])}</a>'))
    filas += [
        ("Licencia", f'<a href="{esc(lic["url_es"])}" rel="license noopener">{esc(lic["corto"])}</a> · {esc(lic["nombre"])}'),
        ("Año", esc(l["anio"])),
        ("Fecha de publicación", esc(fecha_larga(l["fecha_publicacion"]))),
    ]
    if presente(l.get("edicion")):
        filas.append(("Edición", esc(ordinal_edicion(l["edicion"]))))
    if presente(l.get("paginas")):
        filas.append(("Páginas", esc(l["paginas"])))
    filas += [
        ("Editorial", f'{esc(l["editorial"])}, {esc(l["ciudad"])}'),
        ("Colección", esc(l["coleccion"])),
        ("Tipo", esc(l["tipo"])),
        ("Idioma", esc(IDIOMAS[idioma])),
        ("Formato", f'{esc(a["formato"])} · {esc(tam)}'),
    ]
    datos = "\n".join(f"        <dt>{k}</dt><dd>{v}</dd>" for k, v in filas)

    # revisión por pares (solo si hay datos)
    rp = l.get("revision_pares") or {}
    rp_filas = []
    if presente(rp.get("modalidad")):
        rp_filas.append(("Modalidad", esc(str(rp["modalidad"])[:1].upper() + str(rp["modalidad"])[1:])))
    if presente(rp.get("pares_externos")):
        rp_filas.append(("Pares externos", esc(rp["pares_externos"])))
    if presente(rp.get("fecha_aceptacion")):
        rp_filas.append(("Fecha de aceptación", esc(fecha_larga(rp["fecha_aceptacion"]))))
    revision = ""
    if rp_filas:
        dl = "\n".join(f"        <dt>{k}</dt><dd>{v}</dd>" for k, v in rp_filas)
        revision = f"""
      <h2 id="revision">Revisión por pares</h2>
      <p>Esta obra fue evaluada por especialistas externos antes de su publicación, según la
        <a href="/politicas-editoriales/#revision">política de revisión por pares</a> de EPIC.</p>
      <dl class="datos">
{dl}
      </dl>
"""

    botones = [f'<a class="btn btn-tinta btn-descarga" href="{esc(a["nombre"])}" download>'
               f'Descargar PDF<small>{esc(a["formato"])} · {esc(tam)}</small></a>']
    if presente(l.get("zenodo")):
        botones.append(f'<a class="btn btn-borde btn-descarga" href="{esc(l["zenodo"])}" rel="noopener">Ver en Zenodo</a>')

    if portada:
        img = (f'<img class="portada" src="{esc(portada)}" alt="Portada de {esc(titulo)}">')
    else:
        img = '<img class="portada generica" src="/assets/img/logo-cuadrado.png" alt="Logotipo de EPIC (la obra aún no tiene portada)">'

    qr = qr_svg(canonical, f"Código QR que apunta a {canonical}")
    bib, risn = f"{l['slug']}.bib", f"{l['slug']}.ris"
    desc = descripcion_corta(l)

    nav = navegacion("es", "/en/books/")
    cab = cabeza("es", l["titulo"], desc, canonical, robots,
                 extra=meta_busquedores(l) + f'<script type="application/ld+json">\n{json_ld(l)}\n</script>\n',
                 og_tipo="book", imagen=img_portada)
    sub = f'\n      <p class="ficha-sub">{esc(l["subtitulo"])}</p>' if presente(l.get("subtitulo")) else ""

    aviso = ""
    if not l["publicar"]:
        aviso = ('\n    <p class="aviso-borrador" role="note"><strong>Borrador.</strong> Esta ficha no es pública: '
                 'no se indexa y no aparece en el catálogo.</p>')

    return cab + nav + f"""<main id="contenido">
  <header class="cabecera ficha-cab">
    <div class="wrap">{aviso}
      <nav class="ruta" aria-label="Ruta de navegación"><ol>
        <li><a href="/">Inicio</a></li><li><a href="/libros/">Libros</a></li><li><span aria-current="page">{esc(l['titulo'])}</span></li>
      </ol></nav>
      <p class="eyebrow">{esc(l['tipo'])} · {esc(l['coleccion'])}</p>
      <h1>{esc(l['titulo'])}</h1>{sub}
      <p class="ficha-autores">{autores_cab}</p>
      <div class="insignias">
        <span class="pill oa"><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/></svg>Acceso abierto</span>
        <a class="pill lic" href="{esc(lic['url_es'])}" rel="license noopener" title="{esc(lic['nombre'])}">{esc(lic['corto'])}</a>
      </div>
    </div>
  </header>
  <div class="doc ficha">
    <aside class="ficha-lateral" aria-label="Portada y descarga">
      {img}
      <div class="btns">
        {"".join(botones)}
      </div>
    </aside>
    <div class="texto ficha-cuerpo">
{seccion_resumen(l)}

      <h2 id="leer">Leer en línea</h2>
      <div class="visor-pdf" id="visor-pdf" data-pdf="/libros/{esc(l['slug'])}/{esc(a['nombre'])}" data-titulo="{esc(titulo)}">
        <p class="visor-alt">Abre el libro en tu navegador o descárgalo:
          <a href="{esc(a['nombre'])}" target="_blank" rel="noopener">abrir el PDF</a>
          ({esc(a['formato'])} · {esc(tam)}).</p>
      </div>

      <h2 id="datos">Datos de la publicación</h2>
      <dl class="datos">
{datos}
      </dl>

      <h2 id="autores">{"Autor" if len(l["autores"]) == 1 else "Autores"}</h2>
      <ul class="autores">
{autores_html}
      </ul>
{revision}
      <h2 id="citar">Cómo citar</h2>
      <p class="cita" id="cita-apa" lang="{idioma}">{cita_h}</p>
      <div class="btns">
        <button type="button" class="btn btn-borde" id="copiar-apa" hidden>Copiar cita APA</button>
        <a class="btn btn-borde" href="{bib}" download>Descargar BibTeX</a>
        <a class="btn btn-borde" href="{risn}" download>Descargar RIS</a>
      </div>
      <p class="estado" id="estado-copia" role="status" aria-live="polite"></p>
      <p class="nota-pequena">Formato APA 7.ª edición, generado a partir de los datos de la obra.</p>

      <h2 id="licencia">Licencia y reutilización</h2>
      <p><a href="{esc(lic['url_es'])}" rel="license noopener">{esc(lic['nombre'])} ({esc(lic['corto'])})</a>.</p>
      <p>{esc(lic['reuso'])}</p>

      <h2 id="integridad">Verificación de integridad</h2>
      <p>Este es el código SHA-256 del archivo publicado. Si el que calcules en tu equipo es idéntico,
        el archivo no ha sido alterado ni se corrompió en la descarga.</p>
      <code class="hash" id="sha256" tabindex="0" aria-label="SHA-256 del archivo">{esc(a['sha256'])}</code>
      <div class="btns"><button type="button" class="btn btn-borde" id="copiar-sha" hidden>Copiar SHA-256</button></div>
      <h3 class="sub">Cómo comprobarlo</h3>
      <ul>
        <li><strong>macOS y Linux:</strong> <code>shasum -a 256 {esc(a['nombre'])}</code></li>
        <li><strong>Windows (PowerShell):</strong> <code>Get-FileHash {esc(a['nombre'])} -Algorithm SHA256</code></li>
      </ul>

      <h2 id="enlace">Enlace permanente</h2>
      <figure class="qr">
        {qr}
        <figcaption>Escanea el código para abrir esta ficha:<br><a href="{esc(canonical)}">{esc(canonical)}</a></figcaption>
      </figure>
    </div>
  </div>
</main>
<script>
(function () {{
  function $(id) {{ return document.getElementById(id); }}
  var sel = $("selector-idioma");
  if (sel) {{
    var bloques = document.querySelectorAll(".idioma-bloque");
    var botones = sel.querySelectorAll("button");
    var mostrar = function (c) {{
      bloques.forEach(function (b) {{ b.hidden = b.lang !== c; }});
      botones.forEach(function (b) {{ b.setAttribute("aria-pressed", b.dataset.idioma === c ? "true" : "false"); }});
    }};
    sel.hidden = false;
    botones.forEach(function (b) {{ b.addEventListener("click", function () {{ mostrar(b.dataset.idioma); }}); }});
    mostrar(botones[0].dataset.idioma);
  }}
  var visor = $("visor-pdf");
  if (visor) {{
    // Visor PDF.js alojado en el sitio (/assets/pdfjs): funciona en cualquier navegador,
    // también en celulares y aunque el navegador esté configurado para descargar los PDF.
    var marco = document.createElement("iframe");
    marco.src = "/assets/pdfjs/web/viewer.html?file=" + encodeURIComponent(visor.dataset.pdf) + "#zoom=page-width&pagemode=none";
    marco.allow = "fullscreen";
    marco.setAttribute("allowfullscreen", "");
    marco.title = "Visor del PDF: " + visor.dataset.titulo;
    marco.loading = "lazy";
    visor.insertBefore(marco, visor.firstChild);
    visor.classList.add("activo");
  }}
  var estado = $("estado-copia");
  function copiar(idBoton, obtener, mensaje) {{
    var b = $(idBoton);
    if (!b || !navigator.clipboard) return;
    b.hidden = false;
    b.addEventListener("click", function () {{
      navigator.clipboard.writeText(obtener()).then(function () {{
        estado.textContent = mensaje;
      }}, function () {{ estado.textContent = "No se pudo copiar. Selecciona el texto y cópialo a mano."; }});
    }});
  }}
  copiar("copiar-apa", function () {{ return $("cita-apa").textContent; }}, "Cita APA copiada.");
  copiar("copiar-sha", function () {{ return $("sha256").textContent; }}, "SHA-256 copiado.");
}})();
</script>
""" + pie("es") + "</body>\n</html>\n"


# ───────────────────────── catálogo ─────────────────────────

CAT = {
    "es": {"h1": "Libros", "titulo": "Libros", "ruta": "/libros/", "otro": "/en/books/",
           "desc": "Catálogo de libros académicos de acceso abierto publicados por EPIC.",
           "entradilla": "Libros académicos y científicos de acceso abierto: puedes leerlos y descargarlos sin costo. Cada obra cuenta con su propio ISBN y DOI.",
           "vacio": "Pronto publicaremos nuestros primeros títulos.", "ver": "Ver ficha", "pdf": "Descargar PDF",
           "portada": "Portada de", "actual": "Libros"},
    "en": {"h1": "Books", "titulo": "Books", "ruta": "/en/books/", "otro": "/libros/",
           "desc": "Catalog of open-access academic books published by EPIC.",
           "entradilla": "Open-access academic and scientific books: you can read and download them free of charge. Each work has its own ISBN and DOI.",
           "vacio": "We will soon publish our first titles.", "ver": "View record", "pdf": "Download PDF",
           "portada": "Cover of", "actual": "Books"},
}


def render_catalogo(lang, libros):
    c = CAT[lang]
    robots = "index, follow" if libros else "noindex, follow"
    tarjetas = []
    for l in libros:
        href = f"/libros/{l['slug']}/"
        if l.get("portada"):
            im = f'<a href="{href}" tabindex="-1" aria-hidden="true"><img src="{href}{esc(l["portada"])}" alt="" loading="lazy"></a>'
        else:
            im = ""
        autores = ", ".join(nombre_autor(a) for a in l["autores"])
        tarjetas.append(f"""      <article class="libro">
        {im}
        <h3><a href="{href}">{esc(titulo_completo(l))}</a></h3>
        <p>{esc(autores)} · {esc(l['anio'])}</p>
        <p>ISBN {esc(l['isbn'])}</p>
        <div class="acciones">
          <a class="btn btn-tinta" href="{href}" style="padding:9px 16px;font-size:14px;">{c['ver']}</a>
          <a class="btn btn-borde" href="{href}{esc(l['archivo']['nombre'])}" style="padding:9px 16px;font-size:14px;" download>{c['pdf']}</a>
        </div>
      </article>""")
    cuerpo = ("    <div class=\"grid g3\">\n" + "\n".join(tarjetas) + "\n    </div>\n") if tarjetas else \
        f'    <p class="estado-vacio" style="max-width:70ch;">{c["vacio"]}</p>\n'
    return (cabeza(lang, c["titulo"], c["desc"], SITIO + c["ruta"], robots)
            + navegacion(lang, c["otro"], c["actual"])
            + f"""<main id="contenido">
  <header class="cabecera">
    <div class="wrap">
      <h1>{c['h1']}</h1>
      <p class="entradilla">{c['entradilla']}</p>
    </div>
  </header>
  <div class="doc">
{cuerpo}  </div>
</main>
""" + pie(lang) + "</body>\n</html>\n")


# ───────────────────────── sitemap ─────────────────────────

M_INI, M_FIN = "<!-- libros:inicio -->", "<!-- libros:fin -->"


def bloque_sitemap(publicos):
    if not publicos:
        return f"{M_INI}\n  {M_FIN}"
    u = []
    alt = lambda es, en: (f'    <xhtml:link rel="alternate" hreflang="es" href="{SITIO}{es}"/>\n'
                          f'    <xhtml:link rel="alternate" hreflang="en" href="{SITIO}{en}"/>\n'
                          f'    <xhtml:link rel="alternate" hreflang="x-default" href="{SITIO}{es}"/>\n')
    ultimo = max(l.get("fecha_actualizacion") or l["fecha_publicacion"] for l in publicos)
    u.append(f'  <url><loc>{SITIO}/libros/</loc><lastmod>{ultimo}</lastmod>\n{alt("/libros/", "/en/books/")}  </url>')
    u.append(f'  <url><loc>{SITIO}/en/books/</loc><lastmod>{ultimo}</lastmod>\n{alt("/libros/", "/en/books/")}  </url>')
    for l in publicos:
        u.append(f'  <url><loc>{url_ficha(l)}</loc><lastmod>{l.get("fecha_actualizacion") or l["fecha_publicacion"]}</lastmod></url>')
    return f"{M_INI}\n" + "\n".join(u) + f"\n  {M_FIN}"


def actualizar_sitemap(publicos, escribir_ok):
    ruta = os.path.join(RAIZ, "sitemap.xml")
    with open(ruta, encoding="utf-8") as f:
        xml = f.read()
    nuevo = bloque_sitemap(publicos)
    if M_INI in xml:
        xml2 = re.sub(re.escape(M_INI) + r".*?" + re.escape(M_FIN), lambda _: nuevo, xml, flags=re.S)
    else:
        xml2 = xml.replace("</urlset>", f"  {nuevo}\n</urlset>")
    if escribir_ok and xml2 != xml:
        escribir(ruta, xml2)


# ───────────────────────── principal ─────────────────────────

def main():
    p = argparse.ArgumentParser(description="Genera las fichas y el catálogo de libros de EPIC.")
    p.add_argument("--comprobar", action="store_true", help="solo valida; no escribe nada")
    args = p.parse_args()

    archivos = sorted(f for f in os.listdir(DATOS) if f.endswith(".json")) if os.path.isdir(DATOS) else []
    libros, fallos = [], 0
    slugs = set()
    for nombre in archivos:
        l = normalizar(cargar(os.path.join(DATOS, nombre)))
        slug = l.get("slug", "")
        if nombre != f"{slug}.json":
            print(f"✗ {nombre}: el archivo debe llamarse {slug}.json")
            fallos += 1
            continue
        if slug in slugs:
            print(f"✗ {nombre}: slug repetido")
            fallos += 1
            continue
        slugs.add(slug)
        real = os.path.join(LIBROS, slug, l["archivo"].get("nombre", "")) if l["archivo"].get("nombre") else None
        err, av = validar(l, real)
        for m in av:
            print(f"  aviso [{slug}]: {m}")
        if err:
            fallos += 1
            for m in err:
                print(f"✗ [{slug}]: {m}")
            continue
        libros.append(l)

    if fallos:
        sys.exit(f"\n{fallos} libro(s) con errores. No se escribió nada.")
    if args.comprobar:
        print(f"OK: {len(libros)} libro(s) válidos.")
        return

    publicos = sorted((l for l in libros if l["publicar"]),
                      key=lambda l: l["fecha_publicacion"], reverse=True)
    for l in libros:
        carpeta = os.path.join(LIBROS, l["slug"])
        escribir(os.path.join(carpeta, "index.html"), render_ficha(l))
        escribir(os.path.join(carpeta, f"{l['slug']}.bib"), bibtex(l))
        with open(os.path.join(carpeta, f"{l['slug']}.ris"), "w", encoding="utf-8", newline="") as f:
            f.write(ris(l))
        print(f"✓ libros/{l['slug']}/  ({'público' if l['publicar'] else 'borrador, noindex'})")
    escribir(os.path.join(LIBROS, "index.html"), render_catalogo("es", publicos))
    escribir(os.path.join(RAIZ, "en", "books", "index.html"), render_catalogo("en", publicos))
    escribir(os.path.join(RAIZ, "libros.json"), json.dumps({"libros": [
        {"titulo": titulo_completo(l), "autores": [nombre_autor(a) for a in l["autores"]], "anio": l["anio"],
         "isbn": l["isbn"], "doi": l["doi"], "zenodo": l.get("zenodo", ""), "url": url_ficha(l),
         "pdf": url_pdf(l), "portada": f"/libros/{l['slug']}/{l['portada']}" if l["portada"] else ""}
        for l in publicos]}, ensure_ascii=False, indent=2) + "\n")
    actualizar_sitemap(publicos, True)
    print(f"Catálogo: {len(publicos)} libro(s) público(s). sitemap.xml y libros.json al día.")


if __name__ == "__main__":
    main()

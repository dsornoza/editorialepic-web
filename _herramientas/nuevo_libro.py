#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EPIC · Alta de un libro nuevo.

Uso (desde la raíz del repositorio):
  python3 _herramientas/nuevo_libro.py RUTA/libro.pdf RUTA/portada.jpg --slug mi-libro --isbn 978-9942-XX-XXX-X

Qué hace:
  1. Copia el PDF a libros/<slug>/<ISBN>.pdf y la portada a libros/<slug>/portada.<ext>.
  2. Calcula tamaño en bytes y SHA-256 del PDF (y cuenta las páginas si puede).
  3. Crea libros/_datos/<slug>.json con "publicar": false y los campos por completar marcados PENDIENTE.
Después: completa el JSON, cambia "publicar" a true y ejecuta  python3 _herramientas/generar_libros.py
"""
import argparse, hashlib, json, os, re, shutil, sys

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIBROS = os.path.join(RAIZ, "libros")
DATOS = os.path.join(LIBROS, "_datos")
P = "PENDIENTE"


def sha256_de(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def contar_paginas(ruta):
    try:
        from pypdf import PdfReader
        return len(PdfReader(ruta).pages)
    except Exception:
        pass
    datos = open(ruta, "rb").read()
    cuentas = [int(x) for x in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", datos)]
    cuentas += [int(x) for x in re.findall(rb"/Count\s+(\d+)[^>]*?/Type\s*/Pages\b", datos)]
    return max(cuentas) if cuentas else None


def main():
    ap = argparse.ArgumentParser(description="Da de alta un libro: copia archivos, calcula SHA-256 y crea el JSON.")
    ap.add_argument("pdf", help="ruta del PDF final")
    ap.add_argument("portada", help="ruta de la portada (jpg, png, webp o svg)")
    ap.add_argument("--slug", required=True, help="identificador en la URL, p. ej. historia-del-cacao (minúsculas y guiones)")
    ap.add_argument("--isbn", help="ISBN con guiones; el PDF se renombra a <ISBN>.pdf")
    a = ap.parse_args()

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a.slug):
        sys.exit("El slug solo puede tener minúsculas, números y guiones (ej.: historia-del-cacao).")
    if not os.path.isfile(a.pdf) or not a.pdf.lower().endswith(".pdf"):
        sys.exit(f"No encuentro el PDF: {a.pdf}")
    if not os.path.isfile(a.portada):
        sys.exit(f"No encuentro la portada: {a.portada}")
    ext = os.path.splitext(a.portada)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".svg"):
        sys.exit("La portada debe ser jpg, png, webp o svg.")
    ruta_json = os.path.join(DATOS, f"{a.slug}.json")
    if os.path.exists(ruta_json):
        sys.exit(f"Ya existe {os.path.relpath(ruta_json, RAIZ)}. Elige otro slug o bórralo si es un intento anterior.")

    isbn = a.isbn or P + " (ej. 978-9942-00-000-0)"
    nombre_pdf = f"{a.isbn}.pdf" if a.isbn else f"{a.slug}.pdf"
    carpeta = os.path.join(LIBROS, a.slug)
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, nombre_pdf)
    shutil.copyfile(a.pdf, destino)
    portada = "portada" + (".jpg" if ext == ".jpeg" else ext)
    shutil.copyfile(a.portada, os.path.join(carpeta, portada))

    paginas = contar_paginas(destino)
    libro = {
        "publicar": False,
        "slug": a.slug,
        "idioma": "es",
        "tipo": "Libro",
        "coleccion": "Libros EPIC",
        "titulo": P,
        "subtitulo": "",
        "isbn": isbn,
        "doi": "",
        "zenodo": "",
        "anio": P,
        "fecha_publicacion": P + " (AAAA-MM-DD)",
        "edicion": 1,
        "paginas": paginas if paginas else P,
        "ciudad": "Jipijapa, Ecuador",
        "editorial": "EPIC",
        "autores": [
            {"nombres": P, "apellidos": P, "orcid": P + " (0000-0000-0000-0000)",
             "afiliacion": P, "pais": P, "correo": ""}
        ],
        "resumen": {"es": P, "en": P},
        "palabras_clave": {"es": [P], "en": [P]},
        "licencia": "CC-BY-4.0",
        "revision_pares": {"modalidad": "doble ciego", "pares_externos": P, "fecha_aceptacion": P + " (AAAA-MM-DD)"},
        "portada": portada,
        "archivo": {
            "nombre": nombre_pdf,
            "bytes": os.path.getsize(destino),
            "formato": "PDF",
            "sha256": sha256_de(destino),
        },
    }
    os.makedirs(DATOS, exist_ok=True)
    with open(ruta_json, "w", encoding="utf-8") as f:
        json.dump(libro, f, ensure_ascii=False, indent=2)
        f.write("\n")

    rel = os.path.relpath(ruta_json, RAIZ)
    print(f"✓ PDF y portada copiados a libros/{a.slug}/")
    print(f"✓ SHA-256: {libro['archivo']['sha256']}")
    print(f"✓ Creado {rel}")
    print("\nSiguiente paso:")
    print(f"  1. Abre {rel} y reemplaza cada campo {P}.")
    print("     (borra \"revision_pares\" si no aplica; deja \"doi\" y \"zenodo\" vacíos hasta tenerlos)")
    print('  2. Cambia "publicar" a true cuando esté todo listo.')
    print("  3. python3 _herramientas/generar_libros.py")


if __name__ == "__main__":
    main()

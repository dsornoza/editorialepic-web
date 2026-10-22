# Cómo agregar un libro

Cada libro es un archivo `libros/_datos/<slug>.json`. El generador crea a partir de él la ficha, el catálogo, el sitemap y las citas (BibTeX y RIS). Esta carpeta no se publica (empieza con `_`).

## En tres pasos

Desde la raíz del repositorio:

```bash
python3 _herramientas/nuevo_libro.py RUTA/libro.pdf RUTA/portada.jpg --slug mi-libro --isbn 978-9942-XX-XXX-X
```

1. **Alta.** El comando anterior copia el PDF (renombrado como `<ISBN>.pdf`) y la portada a `libros/mi-libro/`, calcula tamaño y SHA-256, cuenta las páginas y crea `libros/_datos/mi-libro.json`.
2. **Completa el JSON.** Reemplaza cada `PENDIENTE`. Si no hay revisión por pares, borra ese bloque. Deja `doi` y `zenodo` vacíos hasta tenerlos (la ficha mostrará «DOI en trámite»). Cambia `"publicar"` a `true`.
3. **Genera.** `python3 _herramientas/generar_libros.py`. Revisa `libros/mi-libro/index.html` y haz commit.

## Reglas

- `publicar: false` (el valor por defecto): la ficha se genera con `noindex` y no entra al catálogo ni al sitemap.
- Con `publicar: true` el generador no escribe nada si hay errores: ISBN o ORCID inválidos, campos `PENDIENTE`, o un PDF cuyo SHA-256 no coincide con el JSON.
- Si cambias el PDF, vuelve a calcular `bytes` y `sha256` (o repite el alta con otro slug).
- Autores: `nombres` y `apellidos` por separado (se necesitan para APA, BibTeX y Google Scholar). `orcid` y `correo` son opcionales.
- Licencia: `"CC-BY-4.0"` (por defecto) o `"CC-BY-NC-ND-4.0"`.
- Sin portada: deja `"portada": ""` y se mostrará el logo.
- `python3 _herramientas/generar_libros.py --comprobar` valida sin escribir.
- Necesita la librería `segno` para el QR (`pip install --user segno`; ya la usa `certificado.py`).

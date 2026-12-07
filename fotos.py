"""Validación y guardado seguro de las fotos de los reportes.

  * No se confía en la extensión ni en el tipo que dice el navegador: la imagen
    se abre con Pillow y se vuelve a guardar como JPEG.
  * Al re-codificar se eliminan los metadatos EXIF (la foto del celular trae el
    GPS exacto de donde se tomó, y eso es un dato personal).
  * Se reduce a 1280 px: es suficiente para el análisis y hace a Ollama más rápido.
  * El nombre en disco es aleatorio (uuid); el nombre original se descarta.
"""
import os
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 50_000_000  # protege contra "bombas de descompresión"
LADO_MAX = 1280
FORMATOS = {"JPEG", "PNG", "WEBP", "MPO"}  # MPO = JPEG de algunos celulares


class FotoInvalida(Exception):
    pass


def guardar_foto(archivo, carpeta: str) -> str:
    """Valida y guarda la foto; devuelve el nombre del archivo guardado."""
    try:
        img = Image.open(archivo)
        if img.format not in FORMATOS:
            raise FotoInvalida("La foto debe ser JPG, PNG o WEBP.")
        img = ImageOps.exif_transpose(img)  # respeta la rotación del celular
        img = img.convert("RGB")
    except FotoInvalida:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise FotoInvalida("No pudimos leer la imagen. Prueba con otra foto.")

    img.thumbnail((LADO_MAX, LADO_MAX))
    os.makedirs(carpeta, exist_ok=True)
    nombre = f"{uuid.uuid4().hex}.jpg"
    img.save(os.path.join(carpeta, nombre), "JPEG", quality=85, optimize=True)  # sin EXIF
    return nombre

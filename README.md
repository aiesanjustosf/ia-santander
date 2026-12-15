# AIE | Resumen Operativo Bancario — Santander

Aplicación independiente basada en la interfaz BBVA suministrada. Python 3.12 recomendado. No requiere mayor contable.

## Instalación local

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Streamlit Community Cloud

Subir todos los archivos de esta carpeta (incluyendo `core/` y `.streamlit/`) a un repositorio privado de GitHub. Crear la aplicación con `app.py` como archivo principal y seleccionar Python 3.12 en las opciones avanzadas. Configurar acceso restringido según las políticas de AIE; no publicar extractos ni datos de clientes en GitHub. Las exportaciones se generan en memoria.

## Identidad visual

Copiar los archivos originales `logo_aie.png` y `favicon_aie.png` desde la app BBVA a `assets/`. No fueron adjuntados en esta solicitud. Si faltan, la app funciona sin logo y con icono bancario.

## Alcance

Resúmenes mensuales Santander Argentina, cuenta corriente en pesos, PDF con texto seleccionable y estructura compatible con la muestra. No se procesan imágenes escaneadas ni movimientos en moneda extranjera. Se conservan las columnas del extracto, y se editan únicamente categoría y observaciones. Se comparan los importes con sus posiciones en el PDF y se verifica el saldo de cada movimiento, saldo final y detalle impositivo disponible. Los avisos tarifarios y las tasas informativas no se suman. Las alícuotas de percepciones inferidas deben revisarse. La clasificación tributaria es un auxiliar, no certificación fiscal.

## Validación

`python validar.py /ruta/al/resumen.pdf` ejecuta el motor y las exportaciones en memoria, sin iniciar Streamlit. El PDF original no se distribuye con el código. El caso de noviembre 2026 aportado concilió 25 movimientos, diferencia $0,00, total operativo $273.144,41 y Ley 25.413 / SIRCREB sin diferencias. La interfaz Streamlit no se ejecutó en el entorno de desarrollo de esta entrega; validar al desplegar. No se probaron otros formatos Santander.

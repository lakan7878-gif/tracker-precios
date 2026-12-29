# Tracker Precios Chile

Sitio estático que muestra **súper ofertas** (50% o más de descuento real) y **ofertas** (desde 25%). El descuento está medido contra el precio habitual del producto, no contra el precio tachado que publica la tienda. Se actualiza solo una vez al día con GitHub Actions. No usa LLM ni servidores.

> Durante la primera semana aparecen pocas ofertas: muchos productos todavía no tienen historial ni otra tienda con la cual compararse.

## Puesta en marcha

1. **Sube la carpeta a un repositorio público** de GitHub, en la rama `main`. En repositorios públicos, Actions y Pages son gratis.
2. **Agrega la clave de Tavily.** Crea una gratis en [app.tavily.com](https://app.tavily.com) y guárdala en *Settings → Secrets and variables → Actions → New repository secret* con el nombre `TAVILY_API_KEY`.
3. **Activa GitHub Pages** en *Settings → Pages*: *Deploy from a branch*, rama `main`, carpeta `/ (root)`.
4. **Haz la primera actualización** en *Actions → Actualización diaria de precios → Run workflow*. Después corre sola todos los días a las 08:17 (07:17 en invierno).

## Qué esperar los primeros días

La primera semana habrá pocas ofertas, y es lo correcto. Un producto solo se publica si hay con qué comparar su precio: SoloTodo, otras tiendas o su propio historial. Los perfumes y la electrónica suelen tener comparación desde el primer día. La ropa casi siempre necesita acumular historial.

## Cómo se decide

| Regla | Detalle |
| --- | --- |
| Precio de referencia | Mediana de los últimos 30 días, sin contar el de hoy. Con menos de 7 días de datos se usa el precio más bajo de otras tiendas en SoloTodo; si no hay, la mediana de al menos 2 tiendas objetivo; si tampoco hay, el historial corto. |
| Súper ofertas | `(referencia − precio) / referencia × 100` igual o mayor a 50. Llevan la etiqueta «Oferta Real ≥50%». |
| Ofertas | El mismo cálculo, entre 25 y 49,9. |
| Posible precio inflado | El tachado supera la referencia en más de 35%. |
| Sin referencia | No se publica. El tachado de la tienda nunca se usa como referencia. |
| Reacondicionados y usados | Se bloquean por título, URL, condición o descripción. Es estricto: una descripción que diga «puede ser usado a diario» también bloquea el producto. |
| Perfumes | Se excluyen decants, muestras, miniaturas, body mist y similares. Solo se comparan entre sí perfumes con igual nombre, concentración, volumen, género y condición de tester. |

Los umbrales, tiendas y búsquedas están en [`scripts/tracker/config.py`](scripts/tracker/config.py).

## De dónde salen los precios

- **Tavily** descubre productos y entrega el texto de las tiendas que no aceptan lectura directa. Usa hasta 30 créditos diarios, 930 al mes de los 1.000 gratuitos. Para bajar el tope crea la variable de Actions `TAVILY_MAX_CREDITOS`.
- **Lectura directa** de las tiendas que lo permiten, para seguir los mismos productos cada día sin gastar créditos. Respeta `robots.txt` y se identifica como bot.
- **SoloTodo** (API pública) entrega precio por tienda, condición y precio con y sin transferencia.

Johnson no está incluida: `johnson.cl` ya no responde como tienda.

## Uso local

Requiere Python 3.11 o superior, sin dependencias.

```sh
python -m http.server 8000                    # ver el sitio en http://localhost:8000
python -m unittest discover -s tests          # probar el motor
python scripts/update_deals.py --simular      # corrida real sin escribir archivos (requiere TAVILY_API_KEY)
python scripts/seed_demo.py                   # volver a los datos de prueba
```

## Estructura

```
index.html, assets/                  sitio
data/deals.json                      ofertas publicadas
data/history.json                    precios de los últimos 30 días
scripts/update_deals.py              actualización diaria
scripts/tracker/                     tiendas, lectura de precios y motor antifraude
tests/                               pruebas del motor
.github/workflows/daily_update.yml   tarea programada
```

const SVG = "http://www.w3.org/2000/svg";

/** Crea un elemento. El texto siempre entra como texto: los títulos vienen de sitios externos. */
export function h(etiqueta, atributos = {}, ...hijos) {
  const [nombre, ...clases] = etiqueta.split(".");
  const esSvg = nombre.startsWith("svg:");
  const el = esSvg ? document.createElementNS(SVG, nombre.slice(4)) : document.createElement(nombre);
  if (clases.length) el.setAttribute("class", clases.join(" "));
  for (const [k, v] of Object.entries(atributos)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...hijos.flat().filter((x) => x != null && x !== false));
  return el;
}

const pesos = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP", maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("es-CL", { maximumFractionDigits: 1 });
export const clp = (n) => pesos.format(n);
export const pct = (n) => `${decimal.format(n)}%`;
export const num = (n) => decimal.format(n);
export const plural = (n, uno, varios) => `${num(n)} ${n === 1 ? uno : varios}`;

/** "2026-12-29" como fecha local, sin corrimiento por zona horaria. */
export const dia = (iso) => new Date(`${iso}T12:00:00`);
export const fechaCorta = (iso) => dia(iso).toLocaleDateString("es-CL", { day: "numeric", month: "short" });

/** Solo se enlaza a direcciones web normales. */
export function urlSegura(u) {
  try {
    const url = new URL(u);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

export function guardado(clave, inicial) {
  try {
    return JSON.parse(localStorage.getItem(clave)) ?? inicial;
  } catch {
    return inicial;
  }
}

export function guardar(clave, valor) {
  try {
    localStorage.setItem(clave, JSON.stringify(valor));
  } catch { /* modo privado: la página funciona igual, solo no recuerda */ }
}

import { grafico } from "./grafico.js";
import { clp, dia, fechaCorta, guardado, guardar, h, num, pct, plural, urlSegura } from "./util.js";

const $ = (id) => document.getElementById(id);
const CATEGORIAS = { todos: "Todos", perfumes: "Perfumes", electronica: "Electrónica", ropa: "Ropa y calzado" };
const LISTAS = { ofertas: "Ofertas", favoritos: "Favoritos", descartados: "Descartados" };
const MOTIVOS = {
  reacondicionado: "Reacondicionados, usados o de exhibición",
  formato: "Decants, muestras y otros formatos de perfume",
  sin_volumen: "Perfumes sin volumen identificable",
  sin_stock: "Sin stock",
  stock_dudoso: "Con stock que no se pudo confirmar",
  ilegible: "Con precio que no se pudo leer",
  sin_confirmar: "Con precio sin confirmar: la copia leída no indica su fecha",
  sin_referencia: "Todavía sin precio de referencia",
  bajo_umbral: "Con descuento real menor a 25%",
};
const MINIMOS = [25, 40, 50, 60];
const SUPER = 50;
const INICIAL = { categoria: "todos", tiendas: [], minimo: 25, ocultarInflados: true, incluirTesters: false, soloTransferencia: false, orden: "descuento", lista: "ofertas" };

let datos = null;
let historial = null;
const filtros = { ...INICIAL, ...guardado("tpc.filtros.v2", {}), lista: "ofertas" };
const favoritos = new Set(guardado("tpc.favoritos", []));
const descartados = new Set(guardado("tpc.descartados", []));

/* ---------- Textos derivados de los datos ---------- */
const MEDIO = { transferencia: "Con transferencia o efectivo", tarjeta_tienda: "Con tarjeta de la tienda", unico: "Precio único publicado" };

function fuente(r) {
  return {
    historial: `Mediana de ${plural(r.dias, "día", "días")}`,
    historial_corto: `Mediana de solo ${plural(r.dias, "día", "días")}`,
    solotodo: `Mínimo de ${plural(r.tiendas, "otra tienda", "otras tiendas")} en SoloTodo`,
    otras_tiendas: `Mediana de ${plural(r.tiendas, "otra tienda", "otras tiendas")}`,
  }[r.fuente];
}

function vendedor(o) {
  if (o.vendedor.oficial) return o.tienda.nombre;
  if (o.vendedor.oficial === false) return `${o.tienda.nombre}, vendido por un tercero${o.vendedor.nombre ? `: ${o.vendedor.nombre}` : ""}`;
  return `${o.tienda.nombre}, vendedor sin identificar`;
}

/* ---------- Filtros ---------- */
function pasaBase(o) {
  if (filtros.categoria !== "todos" && o.categoria !== filtros.categoria) return false;
  return !filtros.tiendas.length || filtros.tiendas.includes(o.tienda.id);
}

function clasificar() {
  const base = datos.ofertas.filter(pasaBase);
  if (filtros.lista !== "ofertas") {
    const ids = filtros.lista === "favoritos" ? favoritos : descartados;
    return { visibles: base.filter((o) => ids.has(o.id)), inflados: [], ocultos: {} };
  }
  const vigentes = base.filter((o) => !descartados.has(o.id));
  const esTester = (o) => o.perfume?.tester && !filtros.incluirTesters;
  const cumple = (o) => o.descuento_real >= filtros.minimo;
  const sinTester = vigentes.filter((o) => !esTester(o));
  return {
    visibles: sinTester.filter((o) => cumple(o) && !(o.posible_inflado && filtros.ocultarInflados)),
    // No cumplen el descuento mínimo justamente porque su rebaja no es real: van aparte.
    inflados: filtros.ocultarInflados ? [] : sinTester.filter((o) => o.posible_inflado && !cumple(o)),
    ocultos: {
      inflados: filtros.ocultarInflados ? sinTester.filter((o) => o.posible_inflado).length : 0,
      testers: vigentes.filter((o) => esTester(o) && cumple(o)).length,
    },
  };
}

function ordenar(lista) {
  const clave = {
    descuento: (o) => -o.descuento_real,
    precio: (o) => o.precio.actual,
    ml: (o) => o.perfume?.precio_100ml ?? Infinity,
  }[filtros.orden];
  return lista.toSorted((a, b) => (clave(a) === clave(b) ? 0 : clave(a) - clave(b)));
}

function cambiar(cambios) {
  Object.assign(filtros, cambios);
  if ("categoria" in cambios) {
    const disponibles = tiendasDelRubro().map((t) => t.id);
    filtros.tiendas = filtros.tiendas.filter((t) => disponibles.includes(t));
  }
  guardar("tpc.filtros.v2", filtros);
  pintar();
}

function tiendasDelRubro() {
  const vistas = new Map();
  for (const o of datos.ofertas) {
    if (filtros.categoria === "todos" || o.categoria === filtros.categoria) vistas.set(o.tienda.id, o.tienda);
  }
  return [...vistas.values()].sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
}

/* ---------- Tarjeta ---------- */
const icono = (d) => h("svg:svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, h("svg:path", { d }));
const ESTRELLA = "M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z";
const EQUIS = "M6 6l12 12M18 6L6 18";
const VOLVER = "M9 7L4 12l5 5M4 12h11a5 5 0 010 10h-2";

function regla(o) {
  const ref = o.referencia.valor, hoy = o.precio.actual, tachado = o.precio.tachado;
  const max = Math.max(ref, hoy, tachado ?? 0);
  const p = (v) => `${(v / max) * 100}%`;
  const tramo = (a, b) => `left:${p(Math.min(a, b))};width:${p(Math.abs(b - a))}`;
  return h("div.regla", { "aria-hidden": "true" },
    hoy < ref && h("span.regla__ahorro", { style: tramo(hoy, ref) }),
    o.posible_inflado && h("span.regla__inflado", { style: tramo(ref, tachado) }),
    tachado && h(`span.regla__tachado${o.posible_inflado ? ".regla__tachado--inflado" : ""}`, { style: `left:${p(tachado)}` }),
    h("span.regla__hoy", { style: `left:${p(hoy)}` }),
    h("span.regla__habitual", { style: `left:${p(ref)}` }));
}

function perfume(o) {
  const p = o.perfume;
  if (!p) return null;
  return h("p.perfume", {},
    p.concentracion && h("strong", {}, p.concentracion),
    p.estuche ? h("span", {}, "Estuche") : p.ml && h("span", {}, `${num(p.ml)} ml`),
    p.precio_100ml && h("span", {}, h("strong", {}, clp(p.precio_100ml)), " por 100 ml"),
    p.tester && h("strong", {}, "Tester"));
}

function bloquePrecio(o) {
  const real = Math.max(0, o.descuento_real);
  const ocultarTarjeta = o.categoria === "electronica" && filtros.soloTransferencia;
  return h("div.precio", {},
    h("p.fleje", {}, h("b", {}, clp(o.precio.actual)), h("span", {}, MEDIO[o.precio.medio])),
    h("p.rebaja", {}, h("b", {}, pct(real)), h("span", {}, o.posible_inflado && !o.oferta_real && o.descuento_anunciado
      ? `de descuento real. La tienda anuncia ${pct(Math.round(o.descuento_anunciado))}` : "bajo su precio habitual")),
    o.precio.tarjeta && !ocultarTarjeta && h("p.otro-precio", {}, o.precio.medio === "tarjeta_tienda" ? "Otros medios de pago " : "Con tarjeta ",
      h("strong", {}, clp(o.precio.tarjeta))));
}

function montos(o) {
  const t = o.precio.tachado;
  const sobre = t && Math.round((t / o.referencia.valor - 1) * 100);
  return h("dl.montos", {},
    h("div", {}, h("dt", {}, "Precio habitual"), h("dd", {}, h("b", {}, clp(o.referencia.valor)), h("span", {}, fuente(o.referencia)))),
    h(`div.montos__tachado${o.posible_inflado ? ".montos__tachado--inflado" : ""}`, {}, h("dt", {}, "Precio tachado"),
      h("dd", {}, h("b", {}, t ? clp(t) : "No publica"), t && h("span", {}, sobre > 0 ? `${sobre}% sobre lo habitual` : "No supera lo habitual"))));
}

function etiquetas(o) {
  return h("ul.etiquetas", {},
    o.oferta_real && h("li.etiqueta--real", {}, "Oferta Real ≥50%"),
    o.posible_inflado && h("li.etiqueta--alerta", {}, "Posible precio inflado"),
    o.verificaciones.map((v) => h("li", {}, v)));
}

function enlaceTienda(o) {
  const url = urlSegura(o.url);
  if (datos.demo || !url) return h("p.nota.tarjeta__pie", {}, datos.demo ? "Ejemplo, sin enlace a la tienda" : "Enlace no disponible");
  return h("a.boton.tarjeta__pie", { href: url, target: "_blank", rel: "noopener noreferrer" }, `Ver en ${o.tienda.nombre}`);
}

function botonFavorito(o) {
  const activo = favoritos.has(o.id);
  return h("button.icono", { type: "button", "aria-pressed": String(activo), "aria-label": `Favorito: ${o.titulo}`, title: activo ? "Quitar de favoritos" : "Guardar en favoritos",
    onclick: () => alternar(favoritos, "tpc.favoritos", o.id, activo ? "Quitado de favoritos" : "Guardado en favoritos") }, icono(ESTRELLA));
}

function tarjeta(o) {
  const fuera = descartados.has(o.id);
  const foto = urlSegura(o.imagen);
  const titulo = h(`div.tarjeta__titulo${foto ? ".tarjeta__titulo--foto" : ""}`, {},
    h("h3", {}, h("button", { type: "button", "aria-haspopup": "dialog", onclick: () => abrirDetalle(o) }, o.titulo)),
    foto && h("img.tarjeta__foto", { src: foto, alt: "", loading: "lazy", width: 72, height: 72,
      onerror: (e) => { e.target.parentNode.classList.remove("tarjeta__titulo--foto"); e.target.remove(); } }),
    perfume(o));
  return h("article.tarjeta", { "data-id": o.id },
    h("div.tarjeta__cabeza", {},
      h("p.tarjeta__tienda", {}, vendedor(o)),
      h("div.tarjeta__acciones", {}, botonFavorito(o),
        h("button.icono", { type: "button", "aria-label": `${fuera ? "Restaurar" : "Descartar"}: ${o.titulo}`, title: fuera ? "Restaurar" : "Ya lo vi, descartar",
          onclick: () => alternar(descartados, "tpc.descartados", o.id, fuera ? "Restaurado" : "Descartado") }, icono(fuera ? VOLVER : EQUIS)))),
    titulo, bloquePrecio(o), regla(o), montos(o), etiquetas(o), enlaceTienda(o));
}

/* ---------- Favoritos y descartados ---------- */
function alternar(conjunto, clave, id, mensaje) {
  const aplicar = () => {
    conjunto.has(id) ? conjunto.delete(id) : conjunto.add(id);
    guardar(clave, [...conjunto]);
    pintar();
  };
  const foco = document.activeElement?.getAttribute("aria-label");
  aplicar();
  if (foco && !$("detalle").open) ([...document.querySelectorAll(".icono")].find((b) => b.getAttribute("aria-label") === foco) ?? $("resultados")).focus({ preventScroll: true });
  avisar(mensaje, aplicar);
}

let relojToast;
function avisar(mensaje, deshacer) {
  clearTimeout(relojToast);
  $("toast").replaceChildren(mensaje, h("button", { type: "button", onclick: () => { deshacer(); $("toast").hidden = true; } }, "Deshacer"));
  $("toast").hidden = false;
  relojToast = setTimeout(() => { $("toast").hidden = true; }, 6000);
}

/* ---------- Detalle con historial ---------- */
async function abrirDetalle(o) {
  const dlg = $("detalle");
  const zona = h("div.detalle__grafico", {}, h("p.nota", {}, "Cargando historial…"));
  const tabla = h("div");
  const r = o.referencia;
  const explicaciones = {
    historial: `El precio habitual es la mediana de ${r.dias} días de precios en ${o.tienda.nombre}, sin contar el de hoy.`,
    historial_corto: `Solo hay ${plural(r.dias, "día", "días")} de precios anteriores. La referencia será más firme desde los 7 días.`,
    solotodo: `Aún no hay 7 días de historial, así que la referencia es el precio más bajo de las otras tiendas que venden este producto nuevo en SoloTodo.`,
    otras_tiendas: `Aún no hay 7 días de historial, así que la referencia es la mediana de otras ${r.tiendas} tiendas que venden el mismo producto.`,
  };
  dlg.replaceChildren(...[
    h("div.detalle__cabeza", {},
      h("div", {}, h("h2", { id: "detalle-titulo" }, o.titulo), h("p", {}, vendedor(o))),
      h("button.icono", { type: "button", "aria-label": "Cerrar", onclick: () => dlg.close() }, icono(EQUIS))),
    zona,
    h("p.detalle__explica", {}, explicaciones[r.fuente]),
    o.posible_inflado && h("p.detalle__explica", {}, `La tienda muestra ${clp(o.precio.tachado)} como precio anterior, ${o.exceso_tachado}% más que lo habitual.`),
    tabla,
    h("div.detalle__pie", {}, enlaceTienda(o)),
  ].filter(Boolean));
  dlg.showModal();
  dlg.scrollTop = 0;

  try {
    historial ??= await cargar("data/history.json");
  } catch {
    zona.replaceChildren(h("p.nota", {}, "No se pudo cargar el historial. Cierra esta ventana y vuelve a intentarlo."));
    return;
  }
  const obs = historial.productos[o.id]?.obs ?? [];
  if (obs.length < 2) {
    zona.replaceChildren(h("p.nota", {}, "Es el primer día que seguimos este producto. La gráfica aparecerá con la próxima actualización."));
    return;
  }
  grafico(zona, obs, r.valor, o.posible_inflado ? o.precio.tachado : null);
  const conTarjeta = obs.some((x) => x.n);
  tabla.replaceChildren(h("details", {}, h("summary", {}, "Ver precios por día"),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Fecha"), h("th", { scope: "col" }, "Precio"), conTarjeta && h("th", { scope: "col" }, "Con tarjeta"))),
      h("tbody", {}, obs.toReversed().map((x) => h("tr", {}, h("td", {}, fechaCorta(x.f)), h("td", {}, clp(x.p)), conTarjeta && h("td", {}, x.n ? clp(x.n) : "")))))));
}

/* ---------- Pintado ---------- */
function botones(contenedor, opciones, activo, alElegir) {
  const foco = contenedor.contains(document.activeElement) ? document.activeElement.dataset.valor : null;
  contenedor.replaceChildren(...opciones.map(([valor, texto]) =>
    h("button", { type: "button", "data-valor": valor, "aria-pressed": String(activo(valor)), onclick: () => alElegir(valor) }, texto)));
  if (foco) [...contenedor.children].find((b) => b.dataset.valor === foco)?.focus();
}

function pintarFiltros() {
  botones($("categorias"), Object.entries(CATEGORIAS), (v) => v === filtros.categoria, (categoria) => cambiar({ categoria }));
  botones($("minimos"), MINIMOS.map((n) => [n, `≥${n}%`]), (v) => v === filtros.minimo, (minimo) => cambiar({ minimo }));
  botones($("tiendas"), [["", "Todas"], ...tiendasDelRubro().map((t) => [t.id, t.nombre])],
    (v) => (v ? filtros.tiendas.includes(v) : !filtros.tiendas.length),
    (v) => cambiar({ tiendas: !v ? [] : filtros.tiendas.includes(v) ? filtros.tiendas.filter((t) => t !== v) : [...filtros.tiendas, v] }));
  const cuenta = { favoritos: favoritos, descartados: descartados };
  botones($("listas"), Object.entries(LISTAS).map(([k, t]) => {
    const n = cuenta[k] && datos.ofertas.filter((o) => cuenta[k].has(o.id)).length;
    return [k, n ? `${t} ${n}` : t];
  }), (v) => v === filtros.lista, (lista) => cambiar({ lista }));
  for (const i of $("filtros").querySelectorAll("input")) {
    i.checked = filtros[i.name];
    const rubro = i.closest("label").dataset.rubro;
    i.closest("label").hidden = Boolean(rubro) && !["todos", rubro].includes(filtros.categoria);
  }
  $("orden").value = filtros.orden;
}

function vacio() {
  if (filtros.lista === "favoritos") return ["Todavía no guardas favoritos", "Toca la estrella de un producto para encontrarlo aquí.", "Ver ofertas", { lista: "ofertas" }];
  if (filtros.lista === "descartados") return ["No has descartado productos", "Los que descartes con la equis quedan aquí y puedes restaurarlos.", "Ver ofertas", { lista: "ofertas" }];
  if (filtros.minimo > MINIMOS[0]) return [`Ninguna oferta llega a ${filtros.minimo}% real con estos filtros`, inicioDelSeguimiento() ?? "Los descuentos de esta magnitud son escasos cuando se miden contra el precio habitual.", `Ver desde ${MINIMOS[0]}%`, { minimo: MINIMOS[0], tiendas: [] }];
  if (!datos.ofertas.length) return ["Hoy no hay ofertas que podamos comprobar", inicioDelSeguimiento() ?? "Ningún producto revisado está 25% o más bajo su precio habitual."];
  return ["No hay ofertas con estos filtros", "Prueba con otra categoría o tienda.", "Restablecer filtros", { ...INICIAL, tiendas: [] }];
}

/** Durante la primera semana casi no hay ofertas porque falta historial: se dice, para que no parezca una falla. */
function inicioDelSeguimiento() {
  const { desde, filtrados } = datos.resumen;
  if (datos.demo || !desde || (new Date(datos.actualizado) - dia(desde)) / 864e5 >= 7) return null;
  const inicio = dia(desde).toLocaleDateString("es-CL", { day: "numeric", month: "long" });
  return `Empezamos a seguir precios el ${inicio} y ${plural(filtrados.sin_referencia, "producto todavía no tiene", "productos todavía no tienen")} con qué compararse. Las ofertas irán apareciendo durante la primera semana.`;
}

function pintar() {
  pintarFiltros();
  const { visibles, inflados, ocultos } = clasificar();
  const enOfertas = filtros.lista === "ofertas";
  const n = visibles.length;
  const superOfertas = enOfertas ? visibles.filter((o) => o.oferta_real) : visibles;
  const ofertas = enOfertas ? visibles.filter((o) => !o.oferta_real) : [];
  $("titulo-resultados").textContent = enOfertas ? plural(superOfertas.length, "súper oferta", "súper ofertas")
    : filtros.lista === "favoritos" ? plural(n, "favorito", "favoritos") : plural(n, "descartado", "descartados");
  $("subtitulo-resultados").textContent = enOfertas ? `${Math.max(SUPER, filtros.minimo)}% o más bajo su precio habitual` : "";

  $("ocultos").replaceChildren(...[
    ocultos.inflados && h("span", {}, `${plural(ocultos.inflados, "oculto", "ocultos")} por posible precio inflado. `,
      h("button.enlace", { type: "button", onclick: () => cambiar({ ocultarInflados: false }) }, "Mostrar")),
    ocultos.testers && h("span", {}, `${plural(ocultos.testers, "tester oculto", "testers ocultos")}. `,
      h("button.enlace", { type: "button", onclick: () => cambiar({ incluirTesters: true }) }, "Incluir")),
  ].filter(Boolean));

  if (superOfertas.length) $("grilla").replaceChildren(...ordenar(superOfertas).map(tarjeta));
  else if (n) $("grilla").replaceChildren(h("p.nota", {}, `Hoy ningún producto llega a ${SUPER}% real con estos filtros. Más abajo están los que bajaron menos.`));
  else {
    const [titulo, texto, accion, cambios] = vacio();
    $("grilla").replaceChildren(h("div.vacio", {}, h("h3", {}, titulo), h("p", {}, texto), accion && h("button.boton", { type: "button", onclick: () => cambiar(cambios) }, accion)));
  }
  $("ofertas").hidden = !ofertas.length;
  $("titulo-ofertas").textContent = plural(ofertas.length, "oferta", "ofertas");
  $("subtitulo-ofertas").textContent = `Entre ${filtros.minimo}% y ${SUPER - 1}% bajo su precio habitual`;
  $("grilla-ofertas").replaceChildren(...ordenar(ofertas).map(tarjeta));
  $("inflados").hidden = !inflados.length;
  $("grilla-inflados").replaceChildren(...ordenar(inflados).map(tarjeta));
}

function pintarFijo() {
  const f = datos.actualizado ? new Date(datos.actualizado) : null;
  if (f) $("fecha").textContent = `Actualizado el ${f.toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long" })} a las ${f.toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit", hour12: false })}`;
  $("aviso-demo").hidden = !datos.demo;
  const horas = f ? (Date.now() - f) / 36e5 : 0;
  if (!datos.demo && horas > 48) {
    $("aviso-antiguo").textContent = `Estos precios tienen ${Math.floor(horas / 24)} días. Confirma el valor en la tienda antes de comprar.`;
    $("aviso-antiguo").hidden = false;
  }
  const { filtrados, revisados, ejemplos_filtrados: ejemplos } = datos.resumen;
  $("filtrados").hidden = false;
  $("filtrados-resumen").textContent = `De ${plural(revisados, "producto revisado", "productos revisados")} en la última actualización, estos no se publicaron.`;
  $("filtrados-conteo").replaceChildren(...Object.entries(filtrados).filter(([k, n]) => n || k === "reacondicionado")
    .map(([k, n]) => h("div", {}, h("dt", {}, MOTIVOS[k] ?? k), h("dd", {}, num(n)))));
  $("filtrados-ejemplos").hidden = !ejemplos.length;
  $("filtrados-ejemplos").querySelector("ul").replaceChildren(...ejemplos.map((e) =>
    h("li", {}, `${e.titulo} `, h("span", {}, `(${e.tienda}: ${e.detalle})`))));
}

async function cargar(ruta) {
  const r = await fetch(ruta, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${ruta}: ${r.status}`);
  return r.json();
}

function conectar() {
  $("filtros").addEventListener("change", (e) => { if (e.target.name) cambiar({ [e.target.name]: e.target.checked }); });
  $("filtros").addEventListener("submit", (e) => e.preventDefault());
  $("orden").addEventListener("change", (e) => cambiar({ orden: e.target.value }));
  $("limpiar").addEventListener("click", () => cambiar({ ...INICIAL, tiendas: [] }));
  $("abrir-filtros").addEventListener("click", (e) => {
    const abierto = $("filtros").classList.toggle("filtros--abiertos");
    e.currentTarget.setAttribute("aria-expanded", String(abierto));
    e.currentTarget.textContent = abierto ? "Cerrar filtros" : "Filtros";
  });
  $("detalle").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });
}

try {
  datos = await cargar("data/deals.json");
  conectar();
  pintarFijo();
  cambiar({ categoria: filtros.categoria in CATEGORIAS ? filtros.categoria : "todos" });
} catch (e) {
  console.error(e);
  $("titulo-resultados").textContent = "No se pudieron cargar las ofertas";
  $("grilla").replaceChildren(h("div.vacio", {}, h("p", {}, location.protocol === "file:"
    ? "Abriste el archivo directamente. Inicia un servidor local con «python -m http.server» en esta carpeta y entra a http://localhost:8000."
    : "Revisa tu conexión y vuelve a cargar la página.")));
}

import { clp, dia, fechaCorta, h } from "./util.js";

const ALTO = 260;
const M = { arriba: 14, abajo: 28, izq: 58, der: 128 };

function escala(max) {
  const base = 10 ** Math.floor(Math.log10(max));
  const paso = [0.2, 0.25, 0.5, 1, 2].map((x) => x * base).find((p) => max / p <= 4.2);
  return { paso, tope: Math.ceil(max / paso) * paso };
}

const corto = (n) => (n === 0 ? "$0" : n >= 1e6 ? `$${(n / 1e6).toLocaleString("es-CL")} M` : `$${(n / 1e3).toLocaleString("es-CL")} mil`);

/** Evolución del precio en escalones: entre dos lecturas el precio se mantiene, no cambia gradualmente. */
export function grafico(contenedor, obs, referencia, tachadoInflado) {
  const dibujar = () => {
    const ancho = Math.max(280, contenedor.clientWidth);
    const { paso, tope } = escala(Math.max(...obs.map((o) => o.p), referencia, tachadoInflado ?? 0) * 1.02);
    const t0 = +dia(obs[0].f), t1 = +dia(obs.at(-1).f);
    const x = (f) => M.izq + ((+dia(f) - t0) / (t1 - t0)) * (ancho - M.izq - M.der);
    const y = (v) => M.arriba + (1 - v / tope) * (ALTO - M.arriba - M.abajo);
    const fin = ancho - M.der;

    const svg = h("svg:svg", {
      viewBox: `0 0 ${ancho} ${ALTO}`, role: "img", tabindex: 0,
      "aria-label": `Precio entre el ${fechaCorta(obs[0].f)} y el ${fechaCorta(obs.at(-1).f)}. Hoy ${clp(obs.at(-1).p)}, habitual ${clp(referencia)}. Usa las flechas para recorrer los días.`,
    });
    for (let v = 0; v <= tope + 1; v += paso) {
      svg.append(h("svg:line.eje", { x1: M.izq, x2: fin, y1: y(v), y2: y(v) }),
        h("svg:text.eje--texto", { x: M.izq - 8, y: y(v) + 4, "text-anchor": "end" }, corto(v)));
    }
    svg.append(h("svg:text.eje--texto", { x: M.izq, y: ALTO - 6 }, fechaCorta(obs[0].f)),
      h("svg:text.eje--texto", { x: fin, y: ALTO - 6, "text-anchor": "end" }, fechaCorta(obs.at(-1).f)));

    const finales = [{ v: obs.at(-1).p, texto: "Hoy", clase: "final" }, { v: referencia, texto: "Habitual", clase: "final--guia" }];
    if (tachadoInflado) finales.push({ v: tachadoInflado, texto: "Tachado", clase: "final--guia" });
    for (const f of finales.slice(1)) svg.append(h("svg:line.guia", { x1: M.izq, x2: fin, y1: y(f.v), y2: y(f.v) }));

    const camino = obs.map((o, i) => (i ? `H${x(o.f)}V${y(o.p)}` : `M${x(o.f)} ${y(o.p)}`)).join("");
    svg.append(h("svg:path.serie", { d: camino }), h("svg:circle.punto", { cx: fin, cy: y(obs.at(-1).p), r: 5 }));

    // Las etiquetas del borde se separan si dos precios quedan casi a la misma altura.
    finales.sort((a, b) => b.v - a.v);
    let previo = -Infinity;
    for (const f of finales) {
      const alto = Math.max(y(f.v) + 4, previo + 17);
      previo = alto;
      svg.append(h(`svg:text.${f.clase}`, { x: fin + 12, y: alto }, `${f.texto} ${clp(f.v)}`));
    }

    const cursor = h("svg:line.cursor", { y1: M.arriba, y2: ALTO - M.abajo, visibility: "hidden" });
    const punto = h("svg:circle.punto", { r: 5, visibility: "hidden" });
    const globo = h("div.globo", { hidden: true });
    svg.append(cursor, punto);
    let actual = obs.length - 1;
    const mostrar = (i) => {
      actual = Math.min(obs.length - 1, Math.max(0, i));
      const o = obs[actual], px = x(o.f);
      for (const [k, v] of [["x1", px], ["x2", px], ["visibility", "visible"]]) cursor.setAttribute(k, v);
      for (const [k, v] of [["cx", px], ["cy", y(o.p)], ["visibility", "visible"]]) punto.setAttribute(k, v);
      globo.replaceChildren(h("b", {}, clp(o.p)), fechaCorta(o.f), o.n ? h("div", {}, `Con tarjeta ${clp(o.n)}`) : "");
      globo.hidden = false;
      const mitad = globo.offsetWidth / 2;
      globo.style.left = `${Math.min(ancho - 2 * mitad, Math.max(0, px - mitad))}px`;
    };
    const esconder = () => {
      globo.hidden = true;
      cursor.setAttribute("visibility", "hidden");
      punto.setAttribute("visibility", "hidden");
    };
    svg.addEventListener("pointermove", (e) => {
      const px = ((e.clientX - svg.getBoundingClientRect().left) / svg.clientWidth) * ancho;
      mostrar(obs.reduce((m, o, i) => (Math.abs(x(o.f) - px) < Math.abs(x(obs[m].f) - px) ? i : m), 0));
    });
    svg.addEventListener("pointerleave", esconder);
    svg.addEventListener("blur", esconder);
    svg.addEventListener("keydown", (e) => {
      const salto = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!salto) return;
      e.preventDefault();
      mostrar(globo.hidden ? actual : actual + salto);
    });
    contenedor.replaceChildren(svg, globo);
  };
  dibujar();
  let ultimo = contenedor.clientWidth;
  const observador = new ResizeObserver(() => {
    if (!contenedor.isConnected) observador.disconnect();
    else if (contenedor.clientWidth !== ultimo) { ultimo = contenedor.clientWidth; dibujar(); }
  });
  observador.observe(contenedor);
}

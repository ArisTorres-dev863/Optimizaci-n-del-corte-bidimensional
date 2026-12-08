import os
import random
import math
import time
import re
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import List, Tuple

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
import matplotlib.patches as patches


# 1. LÓGICA DEL PROBLEMA 2D-CSP Y ALGORITMO GENÉTICO HÍBRIDO

COLOR_CODES = {'r': 'rojo', 'b': 'azul', 'a': 'azul', 'v': 'verde',
               'n': 'negro', 'g': 'gris', 'w': 'blanco', 'y': 'amarillo'}


def color_name(code: str) -> str:
    code = code.strip().lower()
    return COLOR_CODES.get(code, code)


PIECE_LINE = re.compile(r'^(\S+)\s+(\d+)\s+(\d+)\s+(\d+)(?:\s+(\S+))?\s*$')


def parse_colors(token: str) -> List[str]:
    """'r-b' -> ['rojo', 'azul']. Acepta separadores '-', '/' o ','."""
    return [color_name(c) for c in re.split(r'[-/,]', token or "") if c and c != "*"]


def parse_color_order(text: str):
    """Lee una orden de corte por franjas de color.

    Líneas reconocidas:
        Unidad cm                  -> unidad de las medidas (opcional, por defecto cm)
        Franja 5                   -> alto de cada franja (obligatorio)
        Lamina 300 200             -> lámina (ancho, alto) para todos los colores (obligatorio,
                                      salvo que cada color tenga la suya)
        Lamina rojo 300 200        -> lámina específica de un color
        Rotacion si | no           -> permitir girar franjas 90° (opcional, por defecto si)
        Pieza_A 90 120 5 r-b       -> nombre, ancho, alto, cantidad, colores que alternan
    Toda pieza debe traer sus colores.
    """
    cfg = {'unit': 'cm', 'strip': None, 'default_sheet': None,
           'sheet_by_color': {}, 'rotation': True, 'items': []}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line == "#":
            break
        tokens = line.split()
        key = tokens[0].lower()
        if key == "unidad" and len(tokens) >= 2:
            cfg['unit'] = tokens[1]
        elif key == "franja" and len(tokens) >= 2:
            cfg['strip'] = int(tokens[1])
        elif key in ("rotacion", "rotación") and len(tokens) >= 2:
            cfg['rotation'] = tokens[1].lower() in ("si", "sí", "1", "true")
        elif key == "lamina":
            if len(tokens) >= 4:
                cfg['sheet_by_color'][color_name(tokens[1])] = (int(tokens[2]), int(tokens[3]))
            elif len(tokens) >= 3:
                cfg['default_sheet'] = (int(tokens[1]), int(tokens[2]))
        else:
            m = PIECE_LINE.match(line)
            if m:
                colors = parse_colors(m.group(5))
                if not colors:
                    raise ValueError(f"La pieza '{m.group(1)}' no tiene colores "
                                     f"(ejemplo: {m.group(1)} {m.group(2)} {m.group(3)} {m.group(4)} r-b).")
                cfg['items'].append({'name': m.group(1), 'ancho': int(m.group(2)),
                                     'alto': int(m.group(3)), 'qty': int(m.group(4)),
                                     'colors': colors})
    if cfg['strip'] is None:
        raise ValueError("Falta la línea 'Franja <alto>' (ejemplo: Franja 5).")
    if cfg['strip'] <= 0:
        raise ValueError("El alto de franja debe ser mayor a cero.")
    if not cfg['items']:
        raise ValueError("El archivo no tiene piezas (ejemplo: Pieza_A 90 120 5 r-b).")
    colors = {c for it in cfg['items'] for c in it['colors']}
    missing = sorted(c for c in colors if c not in cfg['sheet_by_color'])
    if missing and cfg['default_sheet'] is None:
        raise ValueError("Falta la lámina para: " + ", ".join(missing) +
                         ". Agrega 'Lamina <ancho> <alto>' o 'Lamina <color> <ancho> <alto>'.")
    return cfg


def expand_order(items, strip: int):
    """EXPANSIÓN DEL PEDIDO: cada pieza se convierte en franjas de color.

    Una pieza de ancho W y alto A lleva techo(A / franja) franjas de W × franja;
    los colores se alternan (r, b, r, b, ...). Si A no es múltiplo de la franja,
    la última franja es más angosta (el sobrante exacto).
    Cada franja queda etiquetada con su pieza para armarla después: 'Pieza_A_3-F7'
    (pieza Pieza_A número 3, franja 7).

    Regresa un diccionario color -> lista de franjas (id, nombre, ancho, alto).
    """
    groups = {}
    pid = 1
    for it in items:
        for q in range(1, it['qty'] + 1):
            n_strips = math.ceil(it['alto'] / strip)
            for j in range(n_strips):
                h = min(strip, it['alto'] - j * strip)
                color = it['colors'][j % len(it['colors'])]
                groups.setdefault(color, []).append((pid, f"{it['name']}_{q}-F{j + 1}", it['ancho'], h))
                pid += 1
    return groups


def describe_order(cfg) -> List[str]:
    """Texto que explica cómo se expandió el pedido en franjas."""
    s, u = cfg['strip'], cfg['unit']
    lines = [f"Expansión del pedido en franjas (franja de {s} {u}):"]
    for it in cfg['items']:
        n =math.ceil(it['alto'] / s)
        per_color = {}
        for j in range(n):
            c = it['colors'][j % len(it['colors'])]
            per_color[c] = per_color.get(c, 0) + 1
        detail = ", ".join(f"{k} {v}" for k, v in per_color.items())
        lines.append(
            f"  • {it['qty']} × {it['name']} {it['ancho']} (ancho) × {it['alto']} (alto) "
            f"[{'-'.join(it['colors'])}]: {n} franjas c/u ({detail}) de {it['ancho']} × {s}"
        )
        if it['alto'] % s:
            lines.append(f"    (aviso: {it['alto']} no es múltiplo de {s}; la última franja mide {it['alto'] % s})")
    return lines


def build_color_groups(cfg):
    """Arma los grupos color -> (franjas, (ancho, alto) de su lámina)."""
    groups = expand_order(cfg['items'], cfg['strip'])
    return {c: (parts, cfg['sheet_by_color'].get(c, cfg['default_sheet']))
            for c, parts in groups.items()}


def run_groups(groups, ga_kwargs, progress_cb=None):
    """Corre FFD y el AG una vez por color, cada uno con su lámina."""
    results = {}
    n = len(groups)
    for gi, (name, (parts, (sw, sh))) in enumerate(groups.items()):
        ffd = run_ffd(parts, sw, sh)
        cb = None
        if progress_cb:
            cb = (lambda c, t, gi=gi: progress_cb(gi * t + c, n * t))
        _, _, diag = run_evolution(parts, sw, sh, progress_cb=cb, **ga_kwargs)
        results[name] = {'parts': parts, 'sheet': (sw, sh), 'ffd': ffd, 'diag': diag}
    return results


def build_groups_summary(results, unit: str = "cm", header: List[str] = None) -> str:
    """Resumen global (todos los colores) + el resumen detallado de cada uno."""
    lines = []
    if header:
        lines.extend(header)
        lines.append("")
    lines.append("====================================================================")
    lines.append("  RESUMEN GLOBAL POR COLOR")
    lines.append("====================================================================")
    tot_ag = tot_ffd = tot_l0 = 0
    tot_parts_area = tot_sheet_area = 0
    for name, r in results.items():
        sw, sh = r['sheet']
        area = sum(w * h for _, _, w, h in r['parts'])
        l0 = math.ceil(area / (sw * sh))
        n_ag = r['diag']['num_sheets']
        tot_ag += n_ag
        tot_ffd += r['ffd']['num_sheets']
        tot_l0 += l0
        tot_parts_area += area
        tot_sheet_area += n_ag * sw * sh
        lines.append(
            f"  {name:<10} lámina {sw}×{sh} | {len(r['parts']):4d} franjas | L0 = {l0} | "
            f"FFD = {r['ffd']['num_sheets']} | AG = {n_ag} | Aprov. AG: {r['diag']['utilization_pct']:.2f}%"
        )
    lines.append("--------------------------------------------------------------------")
    lines.append(f"  TOTAL: L0 = {tot_l0} | FFD = {tot_ffd} | AG = {tot_ag} láminas | "
                 f"Aprov. global AG: {tot_parts_area / tot_sheet_area * 100:.2f}%")
    lines.append("")
    for name, r in results.items():
        sw, sh = r['sheet']
        lines.append(build_summary_text(r['parts'], sw, sh, r['ffd'], r['diag'], unit,
                                        title=f"COLOR: {name.upper()}"))
        lines.append("")
    return "\n".join(lines)


class GuillotineSheet:
    """Representa UNA lámina metálica.

    free_rects -> rectángulos libres (x, y, ancho, alto) donde aún se puede cortar.
    placed     -> piezas ya colocadas (x, y, ancho, alto, id, nombre, rotada).
    """
    __slots__ = ['width', 'height', 'free_rects', 'placed']

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.free_rects = [(0, 0, width, height)]  # al inicio toda la lámina está libre
        self.placed = []

    def place_part(self, pid: int, name: str, w: int, h: int, rotated: bool) -> bool:
        """Intenta colocar una pieza. Regresa True si cupo, False si no.

        Paso 1 (BSSF - Best Short Side Fit): de todos los huecos donde cabe la
                pieza, se elige el que deja el MENOR sobrante en su lado corto
                (el hueco que "le queda más justo").
        Paso 2 (SLAS - Shorter Leftover Axis Split): el sobrante del hueco se
                divide con UN corte recto de borde a borde (corte guillotina),
                generando dos nuevos huecos libres.
        """
        best_idx = -1
        best_score = 10**9
        for i, (fx, fy, fw, fh) in enumerate(self.free_rects):
            if w <= fw and h <= fh:
                score = min(fw - w, fh - h)  # BSSF
                if score < best_score:
                    best_score = score
                    best_idx = i
        if best_idx == -1:
            return False

        fx, fy, fw, fh = self.free_rects.pop(best_idx)
        self.placed.append((fx, fy, w, h, pid, name, rotated))

        rem_w = fw - w  # sobrante a la derecha de la pieza
        rem_h = fh - h  # sobrante arriba de la pieza
        if rem_w < rem_h:  # SLAS: corte horizontal (el hueco de arriba conserva todo el ancho)
            if rem_w > 0:
                self.free_rects.append((fx + w, fy, rem_w, h))
            if rem_h > 0:
                self.free_rects.append((fx, fy + h, fw, rem_h))
        else:  # SLAS: corte vertical (el hueco de la derecha conserva toda la altura)
            if rem_h > 0:
                self.free_rects.append((fx, fy + h, w, rem_h))
            if rem_w > 0:
                self.free_rects.append((fx + w, fy, rem_w, fh))
        return True

    def used_area(self) -> int:
        return sum(w * h for _, _, w, h, _, _, _ in self.placed)


def decode_layout(parts, order, rotations, sheet_w: int, sheet_h: int):
    """DECODIFICADOR: convierte un cromosoma (orden + rotaciones) en un plano de corte real.

    Recorre las piezas en el orden indicado por el cromosoma y coloca cada una
    en la PRIMERA lámina donde quepa (First-Fit). Si no cabe en ninguna, abre
    una lámina nueva. El resultado siempre es un plano válido (sin traslapes).
    """
    sheets = []
    for idx, rot in zip(order, rotations):
        pid, name, w, h = parts[idx]
        cabe_normal = (w <= sheet_w and h <= sheet_h)
        cabe_rotada = (h <= sheet_w and w <= sheet_h)
        # Se rota si el gen lo pide (y cabe rotada) o si es la única forma de que quepa.
        if cabe_rotada and (rot == 1 or not cabe_normal):
            w, h = h, w
            is_rot = True
        else:
            is_rot = False

        placed = False
        for s in sheets:
            if s.place_part(pid, name, w, h, is_rot):
                placed = True
                break
        if not placed:
            new_sheet = GuillotineSheet(sheet_w, sheet_h)
            new_sheet.place_part(pid, name, w, h, is_rot)
            sheets.append(new_sheet)
    return sheets


def fitness_of(ind, parts, total_area: int, sheet_w: int, sheet_h: int,
               w_util: float = 100.0, w_compact: float = 14.0):
    """FUNCIÓN DE APTITUD (qué tan buena es una solución; mayor = mejor).

        aptitud = w_util * aprovechamiento + w_compact * (1 - uso_ultima_lamina)

    - aprovechamiento: área de piezas / área de láminas usadas (premia usar menos láminas).
    - (1 - uso_ultima_lamina): premia dejar la última lámina lo más vacía posible,
      lo que ayuda al AG a "vaciarla" y eliminar una lámina completa.
    """
    sheets = decode_layout(parts, ind[0], ind[1], sheet_w, sheet_h)
    num_sheets = len(sheets)
    sheet_area = sheet_w * sheet_h
    utilization = total_area / (num_sheets * sheet_area)
    last_sheet_util = sheets[-1].used_area() / sheet_area

    score = (w_util * utilization) + (w_compact * (1.0 - last_sheet_util))
    diag = {
        'num_sheets': num_sheets,
        'utilization_pct': utilization * 100.0,
        'waste_pct': (1.0 - utilization) * 100.0,
        'last_sheet_pct': last_sheet_util * 100.0,
        'sheets': sheets
    }
    return score, diag


# ------------------------------------------------------------------------------
# OPERADORES GENÉTICOS
# Cada individuo (cromosoma) es una tupla: (orden, rotaciones)
#   orden      -> permutación de las piezas, ej. [4, 0, 2, 1, 3]
#   rotaciones -> 0 = sin rotar, 1 = rotar 90°, ej. [0, 1, 0, 0, 1]
# ------------------------------------------------------------------------------

def ox_crossover(p1, p2):
    """Cruce de Orden (OX): copia un segmento del padre 1 y completa con el
    orden del padre 2, sin repetir piezas (el hijo sigue siendo una permutación válida)."""
    n = len(p1)
    if n < 2:
        return p1[:]
    a, b = sorted(random.sample(range(n), 2))
    child = [None] * n
    segment = p1[a:b + 1]
    child[a:b + 1] = segment
    seg_set = set(segment)
    p2_rem = [x for x in p2 if x not in seg_set]
    idx = 0
    for i in range(n):
        if child[i] is None:
            child[i] = p2_rem[idx]
            idx += 1
    return child


def crossover_one(ind1, ind2, allow_rotation: bool = True):
    """Cruza dos padres: OX para el orden y cruce de un punto para las rotaciones."""
    c1_ord = ox_crossover(ind1[0], ind2[0])
    c2_ord = ox_crossover(ind2[0], ind1[0])
    n = len(ind1[0])
    if allow_rotation and n > 1:
        pt = random.randint(1, n - 1)
        c1_rot = ind1[1][:pt] + ind2[1][pt:]
        c2_rot = ind2[1][:pt] + ind1[1][pt:]
    else:
        c1_rot, c2_rot = ind1[1][:], ind2[1][:]
    return (c1_ord, c1_rot), (c2_ord, c2_rot)


def mutate_one(ind, p_swap: float = 0.30, p_rot: float = 0.07, allow_rotation: bool = True):
    """Mutación dual: 'swap' intercambia dos piezas del orden y 'bit-flip'
    cambia la rotación de algunas piezas (0 -> 1 o 1 -> 0)."""
    order, rot = ind[0][:], ind[1][:]
    n = len(order)
    if n >= 2 and random.random() < p_swap:
        i, j = random.sample(range(n), 2)
        order[i], order[j] = order[j], order[i]
    if allow_rotation:
        for i in range(n):
            if random.random() < p_rot:
                rot[i] = 1 - rot[i]
    return (order, rot)


def tournament_selection(pop, fitnesses, k: int = 3):
    """Selección por torneo: se eligen k individuos al azar y gana el de mejor aptitud."""
    n = len(pop)
    cho = random.sample(range(n), min(k, n))
    best_idx = max(cho, key=lambda i: fitnesses[i])
    return pop[best_idx]


def run_evolution(parts, sheet_w: int, sheet_h: int,
                  pop_size: int = 60, iterations: int = 100,
                  p_cross: float = 0.85, p_swap: float = 0.30, p_rot: float = 0.07,
                  elitism: int = 4, allow_rotation: bool = True,
                  w_util: float = 100.0, w_compact: float = 14.0,
                  seed: int = 42, progress_cb=None):
    """CICLO PRINCIPAL DEL ALGORITMO GENÉTICO.

    1. Crear población inicial aleatoria.
    2. Por cada generación:
       a) Evaluar la aptitud de cada individuo (decodificándolo a un plano de corte).
       b) Guardar el mejor encontrado hasta ahora.
       c) Elitismo: copiar los mejores individuos sin cambios.
       d) Llenar el resto con hijos: torneo -> cruce -> mutación.
    3. Regresar la mejor solución encontrada.
    La semilla fija (seed=42) hace que los resultados sean reproducibles.
    """
    start_time = time.time()
    if seed is not None:
        random.seed(seed)

    n_parts = len(parts)
    total_area = sum(w * h for _, _, w, h in parts)

    # 1. Población inicial: aleatoria, sembrada con la solución FFD (orden por área
    #    decreciente, sin rotar y todo rotado). Así el AG nunca termina peor que FFD,
    #    lo que pasa con muchas piezas iguales (franjas) si se arranca solo al azar.
    ffd_order = sorted(range(n_parts), key=lambda i: parts[i][2] * parts[i][3], reverse=True)
    pop = [(ffd_order[:], [0] * n_parts)]
    if allow_rotation:
        pop.append((ffd_order[:], [1] * n_parts))
    pop = pop[:pop_size]
    while len(pop) < pop_size:
        order = list(range(n_parts))
        random.shuffle(order)
        rot = [random.randint(0, 1) for _ in range(n_parts)] if allow_rotation else [0] * n_parts
        pop.append((order, rot))

    best_overall = None
    best_score = -1.0
    best_diag = None
    best_util_hist = []
    avg_util_hist = []
    logs = []

    for it in range(iterations):
        # 2a-2b. Evaluación y registro del mejor
        fitnesses = []
        utils = []
        for ind in pop:
            score, diag = fitness_of(ind, parts, total_area, sheet_w, sheet_h, w_util, w_compact)
            fitnesses.append(score)
            utils.append(diag['utilization_pct'])
            if score > best_score:
                best_score = score
                best_overall = (ind[0][:], ind[1][:])
                best_diag = diag

        best_util_hist.append(best_diag['utilization_pct'])
        avg_util_hist.append(float(np.mean(utils)))

        if it == 0 or (it + 1) % max(10, iterations // 10) == 0 or it == iterations - 1:
            logs.append(
                f"Gen {it+1:3d} | Mejor Aprov.: {best_diag['utilization_pct']:6.2f}% | "
                f"Láminas: {best_diag['num_sheets']} | Merma: {best_diag['waste_pct']:5.2f}%"
            )

        if progress_cb:
            progress_cb(it + 1, iterations)

        # 2c. Elitismo
        sorted_idx = np.argsort(fitnesses)[::-1]
        new_pop = [(pop[i][0][:], pop[i][1][:]) for i in sorted_idx[:min(elitism, pop_size)]]

        # 2d. Nueva generación: selección, cruce y mutación
        while len(new_pop) < pop_size:
            p1 =tournament_selection(pop, fitnesses, k=3)
            p2 = tournament_selection(pop, fitnesses, k=3)
            if random.random() < p_cross:
                c1, c2 = crossover_one(p1, p2, allow_rotation)
            else:
                c1, c2 = (p1[0][:], p1[1][:]), (p2[0][:], p2[1][:])
            new_pop.append(mutate_one(c1, p_swap, p_rot, allow_rotation))
            if len(new_pop) < pop_size:
                new_pop.append(mutate_one(c2, p_swap, p_rot, allow_rotation))
        pop = new_pop

    best_diag['elapsed_s'] = time.time() - start_time
    best_diag['best_util_hist'] = best_util_hist
    best_diag['avg_util_hist'] = avg_util_hist
    best_diag['logs'] = logs
    return best_overall, best_score, best_diag


TABLE_COLUMNS = ("Color", "Lámina", "ID", "Pieza", "Dim. Original", "Dim. Corte",
                 "Rotación 90°", "Posición (x, y)", "Área")


def layout_to_dataframe(sheets: List[GuillotineSheet], color: str) -> pd.DataFrame:
    rows = []
    for s_idx, sheet in enumerate(sheets, 1):
        for (x, y, w, h, pid, name, rot) in sheet.placed:
            orig_w, orig_h = (h, w) if rot else (w, h)
            rows.append({
                "Color": color,
                "Lámina": f"Lámina #{s_idx}",
                "ID": f"P{pid}",
                "Pieza": name,
                "Dim. Original": f"{orig_w} × {orig_h}",
                "Dim. Corte": f"{w} × {h}",
                "Rotación 90°": "Sí (R)" if rot else "No",
                "Posición (x, y)": f"({x}, {y})",
                "Área": w * h
            })
    return pd.DataFrame(rows, columns=list(TABLE_COLUMNS))


def results_to_dataframe(results) -> pd.DataFrame:
    return pd.concat([layout_to_dataframe(r['diag']['sheets'], name) for name, r in results.items()],
                     ignore_index=True)


def run_ffd(parts, sheet_w: int, sheet_h: int):
    """Heurística base FFD (First-Fit Decreasing): ordena las piezas de mayor a
    menor área, sin rotarlas por elección, y las coloca con el mismo decodificador.
    Sirve como punto de comparación contra el Algoritmo Genético."""
    total_area = sum(w * h for _, _, w, h in parts)
    ffd_order = sorted(range(len(parts)), key=lambda i: parts[i][2] * parts[i][3], reverse=True)
    _, ffd_diag = fitness_of((ffd_order, [0] * len(parts)), parts, total_area, sheet_w, sheet_h)
    return ffd_diag


def build_summary_text(parts, sw: int, sh: int, ffd_diag, diag, unit: str = "cm",
                       title: str = "RESUMEN DE RESULTADOS — OPTIMIZACIÓN DE CORTE 2D (2D-CSP + AG)",
                       algo_name: str = "Algoritmo Genético Híbrido", algo: str = "AG",
                       progress_title: str = "Progreso evolutivo (mejor solución por generación):") -> str:
    """Arma el texto del resumen de resultados (se usa en la ventana y en consola)."""
    sheet_area = sw * sh
    total_area = sum(w * h for _, _, w, h in parts)
    lb_sheets = math.ceil(total_area / sheet_area)  # L0: mínimo teórico de láminas
    ahorro = ffd_diag['num_sheets'] - diag['num_sheets']

    lines = [
        "====================================================================",
        f"  {title}",
        "====================================================================",
        f"  Lámina estándar:              {sw} × {sh} {unit} ({sheet_area:,} {unit}²)",
        f"  Total de piezas:              {len(parts)} piezas ({total_area:,} {unit}²)",
        f"  Cota inferior teórica (L0):   {lb_sheets} láminas",
        "--------------------------------------------------------------------",
        f"  Heurística FFD (base):        {ffd_diag['num_sheets']} láminas | "
        f"Aprov.: {ffd_diag['utilization_pct']:.2f}% | Merma: {ffd_diag['waste_pct']:.2f}%",
        f"  {algo_name + ':':<30}{diag['num_sheets']} láminas | "
        f"Aprov.: {diag['utilization_pct']:.2f}% | Merma: {diag['waste_pct']:.2f}%",
        f"  Tiempo de ejecución:          {diag['elapsed_s']:.2f} segundos",
        "--------------------------------------------------------------------",
        "  Interpretación:",
        f"   - El {algo} usa {ahorro} lámina(s) menos que FFD." if ahorro > 0 else
        f"   - El {algo} usa las mismas láminas que FFD; no se pudo mejorar a la heurística."
        if ahorro == 0 else f"   - El {algo} usa más láminas que FFD; prueba más iteraciones.",
        f"   - El {algo} alcanzó el mínimo teórico L0 (no se puede usar menos láminas)."
        if diag['num_sheets'] == lb_sheets else
        f"   - El {algo} quedó a {diag['num_sheets'] - lb_sheets} lámina(s) del mínimo teórico L0.",
        "====================================================================",
        "",
        f"Desglose por lámina ({algo}):",
    ]
    for idx, s in enumerate(diag['sheets'], 1):
        u = s.used_area() / sheet_area * 100.0
        lines.append(f"  • Lámina #{idx}: {len(s.placed):2d} piezas | Aprovechamiento: {u:5.2f}% | Merma: {100-u:5.2f}%")

    lines.append("\n" + progress_title)
    lines.extend(["  " + line for line in diag['logs']])
    lines.append("\nGlosario:")
    lines.append("  Aprovechamiento = área de piezas / área de láminas usadas.")
    lines.append("  Merma           = 100% - aprovechamiento (material desperdiciado).")
    lines.append("  L0              = techo(área total de piezas / área de una lámina).")
    return "\n".join(lines)


def run_console(text: str):
    """Modo consola: ejecuta una orden e imprime los resultados sin abrir la ventana.
    Uso:  python app_corte_2d_escritorio.py --consola archivo.txt"""
    cfg = parse_color_order(text)
    results = run_groups(build_color_groups(cfg), {'allow_rotation': cfg['rotation']})
    print(build_groups_summary(results, cfg['unit'], describe_order(cfg)))
    print("\nTabla de corte (AG):")
    print(results_to_dataframe(results).to_string(index=False))


# ==============================================================================
# 2. INTERFAZ GRÁFICA DE ESCRITORIO (TKINTER + MATPLOTLIB)
# ==============================================================================

class CuttingApp(tk.Tk):
    """Ventana sencilla:
        arriba     -> Cargar pedido .txt | Calcular | Exportar CSV
        izquierda  -> pedido (solo lectura), hiperparámetros del AG y resultado
        derecha    -> pestañas: Planos de corte, Convergencia, Tabla
    """

    # Hiperparámetros con barra deslizante: (etiqueta, clave, valor inicial, mínimo, máximo)
    GA_PARAMS = [
        ("Población:", "pop_size", 60, 20, 200),
        ("Generaciones:", "iterations", 100, 20, 400),
        ("P. Cruce (OX):", "p_cross", 0.85, 0.1, 1.0),
        ("P. Mut. Swap:", "p_swap", 0.30, 0.0, 1.0),
        ("P. Mut. Rot:", "p_rot", 0.07, 0.0, 0.5),
        ("Elitismo:", "elitism", 4, 1, 15),
    ]

    PARAMS_TITLE = "Hiperparámetros Evolutivos"
    APP_TITLE = "Corte de Láminas de Colores — Algoritmo Genético"

    # Colores reales de cada material (dos tonos para distinguir franjas vecinas)
    MATERIAL_COLORS = {
        'rojo': ['#B03A2E', '#E74C3C'], 'azul': ['#1F618D', '#3498DB'], 'verde': ['#1E8449', '#52BE80'],
        'negro': ['#17202A', '#424949'], 'gris': ['#616A6B', '#909497'], 'blanco': ['#AEB6BF', '#D5D8DC'],
        'amarillo': ['#B7950B', '#F4D03F'],
    }

    def __init__(self):
        super().__init__()
        self.title(self.APP_TITLE)
        self.geometry("1150x720")
        self.minsize(900, 600)

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Big.TButton", font=("Segoe UI", 10, "bold"), padding=(12, 6))
        style.configure("Head.TLabel", font=("Segoe UI", 10, "bold"), foreground="#1B365D")

        self.cfg = None        # pedido cargado del .txt
        self.unit = "cm"
        self.last_df = None
        self._build_ui()
        self._show_order()

    # ------------------------------------------------------------------
    # Construcción de la ventana
    # ------------------------------------------------------------------
    def _build_ui(self):
        # Barra superior con las 3 acciones
        top = ttk.Frame(self, padding=(10, 8))
        top.pack(fill=tk.X)
        self.top_bar = top
        ttk.Button(top, text="📂 Cargar pedido .txt", style="Big.TButton",
                   command=self.load_txt_file).pack(side=tk.LEFT)
        self.lbl_file = ttk.Label(top, text="", style="Head.TLabel")
        self.lbl_file.pack(side=tk.LEFT, padx=12)
        self.btn_export = ttk.Button(top, text="💾 Exportar CSV", command=self.export_csv, state=tk.DISABLED)
        self.btn_export.pack(side=tk.RIGHT)
        self.btn_run = ttk.Button(top, text="▶ Calcular", style="Big.TButton", command=self.start_optimization)
        self.btn_run.pack(side=tk.RIGHT, padx=8)

        # Barra inferior: progreso y estado
        bottom = ttk.Frame(self, padding=(10, 4))
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        self.lbl_status = ttk.Label(bottom, text="Carga un pedido para empezar.", foreground="#5A6772")
        self.lbl_status.pack(side=tk.LEFT)
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=220)
        self.progress.pack(side=tk.RIGHT)

        body = ttk.Frame(self, padding=(10, 0, 10, 0))
        body.pack(fill=tk.BOTH, expand=True)

        # Panel izquierdo
        left = ttk.Frame(body, width=340)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left.pack_propagate(False)

        order_box = ttk.LabelFrame(left, text="Pedido", padding=8)
        order_box.pack(fill=tk.X)
        self.lbl_order = ttk.Label(order_box, text="", justify=tk.LEFT, wraplength=315, font=("Consolas", 9))
        self.lbl_order.pack(anchor="w")

        # Hiperparámetros: barra deslizante + valor actual a la derecha
        ga_box = ttk.LabelFrame(left, text=self.PARAMS_TITLE, padding=8)
        ga_box.pack(fill=tk.X, pady=8)
        self.params_box = ga_box
        self.ga_vars = {}
        for row, (label, key, value, lo, hi) in enumerate(self.GA_PARAMS):
            is_int = isinstance(value, int)
            var = tk.IntVar(value=value) if is_int else tk.DoubleVar(value=value)
            ttk.Label(ga_box, text=label).grid(row=row, column=0, sticky="w", pady=2)
            val_lbl = ttk.Label(ga_box, text=f"{value}" if is_int else f"{value:.2f}", width=5)
            val_lbl.grid(row=row, column=2, sticky="e")

            def _on_move(v, l=val_lbl, integer=is_int):
                l.config(text=f"{int(round(float(v)))}" if integer else f"{float(v):.2f}")

            ttk.Scale(ga_box, from_=lo, to=hi, variable=var, orient=tk.HORIZONTAL, length=150,
                      command=_on_move).grid(row=row, column=1, padx=6, pady=2)
            self.ga_vars[key] = (var, is_int)

        self.var_wutil = tk.StringVar(value="100.0")
        self.var_wcomp = tk.StringVar(value="14.0")
        w_row = ttk.Frame(ga_box)
        w_row.grid(row=len(self.GA_PARAMS), column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(w_row, text="Peso Aprov.:").pack(side=tk.LEFT)
        ttk.Entry(w_row, textvariable=self.var_wutil, width=6).pack(side=tk.LEFT, padx=(3, 10))
        ttk.Label(w_row, text="Peso Comp.:").pack(side=tk.LEFT)
        ttk.Entry(w_row, textvariable=self.var_wcomp, width=6).pack(side=tk.LEFT, padx=3)

        res_box = ttk.LabelFrame(left, text="Resultado", padding=8)
        res_box.pack(fill=tk.X)
        self.lbl_result = ttk.Label(res_box, text="—", justify=tk.LEFT, font=("Consolas", 9))
        self.lbl_result.pack(anchor="w")

        # Panel derecho: pestañas
        self.notebook = ttk.Notebook(body)
        self.notebook.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tab_layouts = ttk.Frame(self.notebook)
        self.tab_conv = ttk.Frame(self.notebook)
        self.tab_table = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_layouts, text="Planos de corte")
        self.notebook.add(self.tab_conv, text="Convergencia")
        self.notebook.add(self.tab_table, text="Tabla")
        self._build_table_tab()
        for tab in (self.tab_layouts, self.tab_conv):
            ttk.Label(tab, text="Carga un pedido y presiona ▶ Calcular.", foreground="#5A6772").pack(expand=True)

    def _build_table_tab(self):
        cols = TABLE_COLUMNS
        self.tree = ttk.Treeview(self.tab_table, columns=cols, show="headings")
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, anchor="center", width=95)
        vsb = ttk.Scrollbar(self.tab_table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # ------------------------------------------------------------------
    # Pedido (solo se carga desde .txt)
    # ------------------------------------------------------------------
    def _show_order(self, filename: str = ""):
        cfg = self.cfg
        if cfg is None:
            self.lbl_file.config(text="Ningún pedido cargado")
            self.lbl_order.config(text="—")
            return
        u = cfg['unit']
        self.lbl_file.config(text=filename)
        lines = []
        if cfg['default_sheet']:
            lines.append(f"Lámina:  {cfg['default_sheet'][0]} × {cfg['default_sheet'][1]} {u}")
        for c, (w, h) in cfg['sheet_by_color'].items():
            lines.append(f"Lámina {c}: {w} × {h} {u}")
        lines.append(f"Franja:  {cfg['strip']} {u}")
        lines.append("")
        for it in cfg['items']:
            lines.append(f"{it['qty']:>3} × {it['ancho']}×{it['alto']}  {'-'.join(it['colors'])}")
        groups = expand_order(cfg['items'], cfg['strip'])
        lines.append("")
        lines.append("Franjas por color:")
        for c, parts in groups.items():
            lines.append(f"  {c:<8} {len(parts)}")
        self.lbl_order.config(text="\n".join(lines))

    def load_txt_file(self):
        path = filedialog.askopenfilename(
            title="Seleccionar pedido (.txt)",
            filetypes=[("Archivos de texto", "*.txt"), ("Todos los archivos", "*.*")]
        )
        if path:
            self.load_order_path(path)

    def load_order_path(self, path: str) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = parse_color_order(f.read())
        except Exception as e:
            messagebox.showerror("Error en el pedido", f"{os.path.basename(path)}:\n{e}")
            return False
        self.cfg = cfg
        self.unit = cfg['unit']
        self._show_order(os.path.basename(path))
        self.lbl_result.config(text="—")
        self.lbl_status.config(text="Pedido cargado. Presiona ▶ Calcular.")
        return True

    # ------------------------------------------------------------------
    # Cálculo
    # ------------------------------------------------------------------
    def _read_ga_params(self):
        """Lee los hiperparámetros (barras y pesos); lanza ValueError si un peso no es número."""
        params = {key: int(round(var.get())) if is_int else float(var.get())
                  for key, (var, is_int) in self.ga_vars.items()}
        try:
            params['w_util'] = float(self.var_wutil.get())
            params['w_compact'] = float(self.var_wcomp.get())
        except ValueError:
            raise ValueError("Los pesos (Peso Aprov. y Peso Comp.) deben ser números.")
        return params

    def start_optimization(self):
        if self.cfg is None:
            messagebox.showwarning("Sin pedido", "Carga primero un pedido .txt.")
            return
        try:
            params = self._read_ga_params()
        except ValueError as e:
            messagebox.showerror("Hiperparámetros", str(e))
            return

        cfg = self.cfg
        groups = build_color_groups(cfg)
        u = self.unit
        for mat, (parts, (gw, gh)) in groups.items():
            for _, name, w, h in parts:
                if not ((w <= gw and h <= gh) or (cfg['rotation'] and h <= gw and w <= gh)):
                    messagebox.showerror("Franja demasiado grande",
                                         f"La franja {name} ({w}x{h} {u}) no cabe en la lámina {mat} ({gw}x{gh} {u}).")
                    return

        params.update(allow_rotation=bool(cfg['rotation']), seed=42)
        self.btn_run.config(state=tk.DISABLED)
        self.btn_export.config(state=tk.DISABLED)
        self.progress["value"] = 0
        self.lbl_status.config(text="Calculando…")
        threading.Thread(target=self._run_worker, args=(groups, params), daemon=True).start()

    def _run_worker(self, groups, params):
        # Hilo aparte para que la ventana no se congele. Un AG por color.
        try:
            def progress_cb(curr, total):
                pct = curr / total * 100.0
                self.after(0, lambda: self.progress.configure(value=pct))

            results = run_groups(groups, params, progress_cb=progress_cb)
            self.after(0, lambda: self._display_results(results))
        except Exception as e:
            msg = str(e)
            self.after(0, lambda: self._on_error(msg))

    def _on_error(self, msg):
        self.btn_run.config(state=tk.NORMAL)
        self.lbl_status.config(text="Error durante el cálculo.")
        messagebox.showerror("Error", msg)

    def _display_results(self, results, header=None):
        self.btn_run.config(state=tk.NORMAL)
        self.btn_export.config(state=tk.NORMAL)
        self.progress["value"] = 100

        # Resultado resumido en el panel izquierdo
        lines = [f"{'Color':<8}{'Láminas':>8}{'Aprov.':>9}"]
        tot_sheets = tot_l0 = 0
        parts_area = sheets_area = 0
        for name, r in results.items():
            sw, sh = r['sheet']
            area = sum(w * h for _, _, w, h in r['parts'])
            n = r['diag']['num_sheets']
            tot_sheets += n
            tot_l0 += math.ceil(area / (sw * sh))
            parts_area += area
            sheets_area += n * sw * sh
            lines.append(f"{name:<8}{n:>8}{r['diag']['utilization_pct']:>8.1f}%")
        total_pct = parts_area / sheets_area * 100.0
        lines.append("─" * 25)
        lines.append(f"{'Total':<8}{tot_sheets:>8}{total_pct:>8.1f}%")
        lines.append("")
        lines.append(f"Mínimo teórico: {tot_l0} láminas")
        lines.append("✔ Se alcanzó el mínimo" if tot_sheets == tot_l0 else
                     f"A {tot_sheets - tot_l0} lámina(s) del mínimo")
        self.lbl_result.config(text="\n".join(lines))

        elapsed = sum(r['diag']['elapsed_s'] for r in results.values())
        self.lbl_status.config(text=f"Listo en {elapsed:.1f} s: {tot_sheets} láminas, {total_pct:.1f}% de aprovechamiento.")

        # Tabla
        self.last_df = results_to_dataframe(results)
        self.tree.delete(*self.tree.get_children())
        for row in self.last_df.itertuples(index=False):
            self.tree.insert("", tk.END, values=tuple(row))

        self._plot_layouts(results)
        self._plot_convergence(results)

    def _clear_frame(self, frame):
        for w in frame.winfo_children():
            w.destroy()

    # ------------------------------------------------------------------
    # Gráficas
    # ------------------------------------------------------------------
    def _embed(self, fig, frame):
        canvas = FigureCanvasTkAgg(fig, master=frame)
        canvas.draw()
        toolbar = NavigationToolbar2Tk(canvas, frame)
        toolbar.update()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        return canvas, toolbar

    def _plot_layouts(self, results):
        """Una lámina por recuadro, con sus franjas pintadas del color real.
        El rayado gris es la merma (material que sobra)."""
        self._clear_frame(self.tab_layouts)
        all_sheets = [(mat, i, s, r['sheet']) for mat, r in results.items()
                      for i, s in enumerate(r['diag']['sheets'], 1)]
        cols = 2 if len(all_sheets) > 1 else 1
        rows = math.ceil(len(all_sheets) / cols)
        fig = Figure(figsize=(9.5, 3.6 * rows + 1.0), dpi=100)
        palette = ['#1F618D', '#239B56', '#B7950B', '#BA4A00', '#7D3C98', '#148F77', '#B03A2E', '#566573', '#D68910']
        unit = self.unit
        self._ax_info = {}   # eje de matplotlib -> (color, número de lámina, lámina) para el clic

        for idx, (mat, s_num, sheet, (sw, sh)) in enumerate(all_sheets):
            ax = fig.add_subplot(rows, cols, idx + 1)
            self._ax_info[ax] = (mat, s_num, sheet)
            ax.set_xlim(0, sw)
            ax.set_ylim(0, sh)
            ax.set_aspect('equal')
            ax.add_patch(patches.Rectangle((0, 0), sw, sh, facecolor='#EAECEE', edgecolor='#1C2833',
                                           lw=1.6, hatch='///'))
            tones = self.MATERIAL_COLORS.get(mat.lower())
            for (x, y, w, h, pid, name, rot) in sheet.placed:
                color = tones[(pid // 2) % 2] if tones else palette[pid % len(palette)]
                thin = min(w, h) < 0.06 * min(sw, sh)  # franjas delgadas: etiqueta pequeña de una línea
                # Pieza opaca: así el achurado solo se ve en la merma (espacio sobrante)
                ax.add_patch(patches.Rectangle((x, y), w, h, facecolor=color, edgecolor='white',
                                               lw=0.4 if thin else 1.1))
                if thin:
                    ax.text(x + w / 2, y + h / 2, name, color='white', ha='center', va='center',
                            fontsize=3.2, rotation=90 if h > w else 0)
                else:
                    lbl = f"{name}\n{w}x{h}" + (" (R)" if rot else "")
                    ax.text(x + w / 2, y + h / 2, lbl, color='white', ha='center', va='center',
                            fontsize=6.8, fontweight='bold')
            u = sheet.used_area() / (sw * sh) * 100.0
            prefix = f"{mat.capitalize()} — " if len(results) > 1 else ""
            ax.set_title(f"{prefix}Lámina #{s_num} ({len(sheet.placed)} pzas)\nAprov.: {u:.2f}% | Merma: {100-u:.2f}%",
                         fontsize=9.5, fontweight='bold')
            ax.set_xlabel(f"Ancho ({unit})", fontsize=8)
            ax.set_ylabel(f"Alto ({unit})", fontsize=8)
            ax.tick_params(labelsize=7.5)

        fig.tight_layout()

        # Etiqueta abajo a la derecha: muestra la franja a la que se le da clic
        self.lbl_strip = ttk.Label(self.tab_layouts, text="Da clic en una franja para ver su tamaño.",
                                   font=("Segoe UI", 10, "bold"), foreground="#1B365D", padding=(8, 4))
        self.lbl_strip.pack(side=tk.BOTTOM, anchor="e")
        self._highlight = None
        self._layout_canvas, self._layout_toolbar = self._embed(fig, self.tab_layouts)
        self._layout_canvas.mpl_connect("button_press_event", self._on_strip_click)

    def _on_strip_click(self, event):
        """Al dar clic sobre una franja: la remarca y muestra su tamaño abajo a la derecha."""
        if self._layout_toolbar.mode or event.inaxes not in self._ax_info:
            return  # se está usando zoom/mover, o el clic fue fuera de una lámina
        mat, s_num, sheet = self._ax_info[event.inaxes]
        xd, yd = event.xdata, event.ydata
        for (x, y, w, h, pid, name, rot) in sheet.placed:
            if x <= xd <= x + w and y <= yd <= y + h:
                orig_w, orig_h = (h, w) if rot else (w, h)
                u = self.unit
                self.lbl_strip.config(
                    text=f"{mat.capitalize()} · Lámina #{s_num} · {name} · Tamaño: {orig_w} × {orig_h} {u}"
                         f" · Posición: ({x}, {y})" + (" · Girada 90°" if rot else "")
                )
                if self._highlight is not None:
                    self._highlight.remove()
                self._highlight = event.inaxes.add_patch(
                    patches.Rectangle((x, y), w, h, fill=False, edgecolor='#F1C40F', lw=2.2, zorder=10))
                self._layout_canvas.draw_idle()
                return
        self.lbl_strip.config(text=f"{mat.capitalize()} · Lámina #{s_num} · Merma (espacio sin usar)")

    def _plot_convergence(self, results):
        """Curva de convergencia: mejor global, promedio poblacional y FFD, por color."""
        self._clear_frame(self.tab_conv)
        fig = Figure(figsize=(8.8, 5.2), dpi=105)
        ax = fig.add_subplot(111)
        palette = ['#1B4F72', '#B03A2E', '#1E8449', '#7D3C98', '#B7950B', '#566573']
        multi = len(results) > 1
        for gi, (mat, r) in enumerate(results.items()):
            diag, ffd_diag = r['diag'], r['ffd']
            tones = self.MATERIAL_COLORS.get(mat.lower())
            color = tones[0] if tones else palette[gi % len(palette)]
            tag = f"{mat}: " if multi else ""
            gens_x = np.arange(1, len(diag['best_util_hist']) + 1)
            # Las primeras líneas van más gruesas para que se vean aunque otro color tenga los mismos valores
            ax.plot(gens_x, diag['best_util_hist'], color=color, lw=2.5 + 2.0 * (len(results) - 1 - gi),
                    label=f"{tag}Mejor aprovechamiento global ({diag['best_util_hist'][-1]:.2f}%)")
            ax.plot(gens_x, diag['avg_util_hist'], color=color, lw=1.7, ls='--', alpha=0.7,
                    label=f"{tag}Promedio poblacional ({diag['avg_util_hist'][-1]:.2f}%)")
            ax.axhline(ffd_diag['utilization_pct'], color=color if multi else '#D35400', ls=':', lw=2.0,
                       label=f"{tag}Heurística FFD ({ffd_diag['utilization_pct']:.2f}%)")
        ax.set_title("Curva de Convergencia del Algoritmo Genético (2D-CSP)", fontsize=12, fontweight='bold')
        ax.set_xlabel("Generación", fontweight='bold')
        ax.set_ylabel("Aprovechamiento del Material (%)", fontweight='bold')
        ax.grid(True, ls='--', alpha=0.35)
        ax.legend(loc='lower right')
        fig.tight_layout()
        self._embed(fig, self.tab_conv)

    def export_csv(self):
        if self.last_df is None:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            initialfile="plan_de_corte.csv",
            filetypes=[("Archivo CSV", "*.csv")]
        )
        if path:
            self.last_df.to_csv(path, index=False, encoding="utf-8-sig")
            messagebox.showinfo("Exportado", f"Plan de corte guardado en:\n{path}")


if __name__ == "__main__":
    import sys
    if "--consola" in sys.argv:
        files = [a for a in sys.argv[1:] if not a.startswith("--")]
        if files:
            with open(files[0], "r", encoding="utf-8") as f:
                run_console(f.read())
        else:
            print("Uso: python app_corte_2d_escritorio.py --consola archivo.txt")
    else:
        app = CuttingApp()
        app.mainloop()

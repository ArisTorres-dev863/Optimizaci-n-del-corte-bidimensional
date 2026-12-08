# Corte de láminas de colores con Algoritmo Genético (AG)

Programa de escritorio (Python + Tkinter) que resuelve un problema de **corte 2D (2D-CSP)**:
acomodar las franjas de colores de un pedido en láminas rectangulares usando **el menor número
de láminas posible**, con cortes tipo guillotina.

## Contenido de la carpeta

| Archivo | Qué es |
|---|---|
| `app_corte_2d_escritorio.py` | El programa completo (lógica + ventana). |
| `ejemplos/ejemplo_doctor.txt` | Pedido del pizarrón: lámina 200 × 300, franjas de 5 cm. |
| `ejemplos/01_pizarron_rojo_azul.txt` | Piezas largas rojo-azul, franjas de 5 cm. |
| `ejemplos/06_sin_rotacion.txt` | Franjas de 10 cm, donde FFD no llega al mínimo. |
| `ejemplos/pedido_dificil.txt` | 4 piezas, 3 colores, franjas de 15 cm (el más difícil). |

## Requisitos

```
pip install numpy pandas matplotlib
```
Tkinter ya viene incluido con Python en Windows.

## Cómo usarlo

**Con ventana:**
```
python app_corte_2d_escritorio.py
```
1. **📂 Cargar pedido .txt**: elegir un archivo de la carpeta `ejemplos`.
2. Ajustar los hiperparámetros con las barras (opcional).
3. **▶ Calcular**.
4. Ver las pestañas **Planos de corte**, **Convergencia** y **Tabla**. Con **💾 Exportar CSV** se
   guarda la tabla de cortes.

**Por consola (sin ventana):**
```
python app_corte_2d_escritorio.py --consola ejemplos\ejemplo_doctor.txt
```

## Formato del pedido (.txt)

```
Unidad cm
Lamina 200 300          // ancho y alto de la lámina
Franja 5                // alto de cada franja
Rotacion si             // si / no: permitir girar franjas 90°
// nombre   ancho  alto  cantidad  colores
P120x90     90     120   5         r-b
P90x60      60     90    10        r-b
#
```
- Colores: `r` rojo, `b` / `a` azul, `v` verde, `n` negro, `g` gris, `w` blanco, `y` amarillo.
- Cada pieza se divide en franjas de `Franja` cm de alto; los colores se van alternando
  (r, b, r, b, …). Si el alto no es múltiplo de la franja, la última franja es más angosta.
- Cada color se corta en sus propias láminas (un problema por color).
- También se puede poner una lámina distinta por color: `Lamina rojo 300 200`.
- Las líneas que empiezan con `//` son comentarios; `#` marca el final.

## Cómo funciona

### 1. Representación de una solución (cromosoma)
- **Orden**: permutación de las franjas, por ejemplo `[4, 0, 2, 1, 3]`.
- **Rotaciones**: un bit por franja (0 = normal, 1 = girada 90°).

### 2. Decodificador guillotina (de cromosoma a plano de corte)
Las franjas se colocan en el orden del cromosoma, cada una en la **primera lámina donde quepa**
(First-Fit):
- **BSSF** (*Best Short Side Fit*): de los huecos libres se elige el que le queda más justo.
- **SLAS** (*Shorter Leftover Axis Split*): el sobrante se divide con un corte recto de borde a
  borde (guillotina), generando dos huecos nuevos.

### 3. Función de aptitud (mayor = mejor)
```
F = 100 · aprovechamiento + 14 · (1 − uso de la última lámina)
```
- *Aprovechamiento* = área de franjas / área de láminas usadas (premia usar menos láminas).
- El segundo término premia dejar la última lámina casi vacía, para que el AG pueda eliminarla.
- Los pesos (100 y 14) se pueden cambiar en la ventana.

### 4. Algoritmo genético
1. **Población inicial** aleatoria, sembrada con la solución FFD (así nunca termina peor que FFD).
2. Por cada generación:
   - Evaluar cada individuo con el decodificador.
   - **Elitismo**: los mejores pasan sin cambios.
   - **Selección por torneo** (k = 3).
   - **Cruce OX** (*Order Crossover*) para el orden y cruce de un punto para las rotaciones.
   - **Mutación**: *swap* (intercambiar dos franjas) y *bit-flip* (girar franjas).
3. Se regresa la mejor solución encontrada. Semilla fija (42): los resultados se pueden repetir.

### 5. Referencias de comparación
- **FFD** (*First-Fit Decreasing*): franjas ordenadas de mayor a menor área, con el mismo
  decodificador. Es la heurística base.
- **L0** = techo(área total de franjas / área de una lámina): mínimo teórico de láminas.

## Hiperparámetros (barras de la ventana)

| Parámetro | Valor inicial | Rango | Qué controla |
|---|---|---|---|
| Población | 60 | 20 – 200 | Número de soluciones por generación |
| Generaciones | 100 | 20 – 400 | Número de ciclos de evolución |
| P. Cruce (OX) | 0.85 | 0.1 – 1.0 | Probabilidad de cruzar dos padres |
| P. Mut. Swap | 0.30 | 0 – 1.0 | Probabilidad de intercambiar dos franjas |
| P. Mut. Rot | 0.07 | 0 – 0.5 | Probabilidad de girar cada franja |
| Elitismo | 4 | 1 – 15 | Mejores individuos que pasan intactos |

Con los valores iniciales se evalúan 60 × 100 = **6 000 soluciones** por color.

## Resultados con los ejemplos (semilla 42)

| Pedido | L0 | FFD | AG | Aprovechamiento AG |
|---|---|---|---|---|
| ejemplo_doctor | 2 | 2 | 2 | 90.00 % |
| 01_pizarron_rojo_azul | 6 | 6 | 6 | 70.83 % |
| 06_sin_rotacion | 2 | 3 | **2** | 90.00 % |
| pedido_dificil | 6 | 8 | **7** | 75.06 % |

En `06_sin_rotacion` y `pedido_dificil` el AG usa menos láminas que la heurística FFD.

## Pestañas de la ventana

- **Planos de corte**: cada lámina con sus franjas pintadas del color real; el rayado gris es la
  merma. Al dar clic en una franja se muestra su tamaño y posición.
- **Convergencia**: mejor aprovechamiento y promedio de la población por generación, contra FFD.
- **Tabla**: cada corte (color, lámina, pieza, medidas, rotación, posición, área).

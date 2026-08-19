# 4DLang

Un esolang experimental cuya memoria y ejecución viven en un espacio de
**cuatro dimensiones**: `Z^4`.

Cada celda de memoria se identifica con cuatro coordenadas:

```
(x, y, z, t)
```

El puntero del programa recorre ese espacio y las instrucciones modifican
cualquiera de las cuatro coordenadas. **T no es tiempo**: es una cuarta
coordenada independiente e isótropa, tratada por el engine exactamente igual
que X, Y y Z. (Una interpretación temporal de T se explora por separado como
Fase 2, más abajo.)

Esto es un experimento, no un lenguaje práctico: el objetivo es un modelo
computacional extraño, pequeño, determinista y completamente medible.

---

## 1. Modelo computacional

| Concepto | Definición |
|---|---|
| Espacio de memoria | `Z^4`, enteros ilimitados en las cuatro coordenadas |
| Celda | entero de precisión arbitraria, valor por defecto `0` |
| Puntero | `(x, y, z, t)`; las operaciones actúan sobre la celda bajo el puntero |
| Instruction Pointer | índice en la lista de instrucciones del programa |
| Memoria | **sparse**: `dict[(x,y,z,t)] → int`; solo existen celdas tocadas |
| Límites | opcional `--bounds N`: `|coordenada| <= N`; sin límites: espacio infinito |
| Fuera del espacio | error determinista (`fuera de límites`), nunca comportamiento indefinido |
| Ejecución | ciclo fetch-execute; `HALT` detiene la máquina |
| Input | cola de enteros (`--input`); si está vacía, `IN` escribe `0` |
| Output | enteros emitidos por `OUT` |
| Contadores | pasos, celdas visitadas, celdas escritas |

**Estado mínimo**: `Memory`, `IP`, `Pointer=(x,y,z,t)`, `Registers`
(dirección del último movimiento, input/output), `Halted`, `Step counter`.

**Determinismo**: sin azar y sin reloj de pared; mismo programa + mismos
inputs ⇒ mismo estado final, mismo output, mismos pasos, misma trayectoria,
misma memoria (verificado por tests).

---

## 2. ISA (17 opcodes)

### Movimiento
| Opcode | Efecto |
|---|---|
| `X+` `X-` | `x ← x ± 1` |
| `Y+` `Y-` | `y ← y ± 1` |
| `Z+` `Z-` | `z ← z ± 1` |
| `T+` `T-` | `t ← t ± 1` |

### Operaciones
| Opcode | Efecto |
|---|---|
| `INC` | celda actual + 1 |
| `DEC` | celda actual − 1 |
| `ZERO` | celda actual = 0 |
| `SWAP` | intercambia la celda actual con la celda adyacente en la dirección del último movimiento (por defecto `+X`) |

### Control
| Opcode | Efecto |
|---|---|
| `JMP rel` | salto incondicional relativo (o por etiqueta) |
| `JZ rel` | salto si la celda actual es 0 |
| `JNZ rel` | salto si la celda actual no es 0 |
| `HALT` | detiene la máquina |

### IO
| Opcode | Efecto |
|---|---|
| `OUT` | emite el valor de la celda actual |
| `IN` | lee un entero de la entrada y lo escribe en la celda actual (0 si no hay) |

El argumento de un salto es relativo a la propia instrucción: `JMP -2`
vuelve dos instrucciones atrás. Las etiquetas (`nombre:`) se resuelven a
desplazamientos en el parseo. `#` y `;` inician comentarios.

---

## 3. Semántica 4D

El comportamiento "4D" es observable, no cosmético:

- el **puntero** es un vector completo `(x,y,z,t)`;
- cada movimiento cambia exactamente una coordenada;
- **T es isótropa**: el mismo opcode `T±` mueve la misma unidad que `X±`;
- la **trayectoria** completa se registra con `trace`;
- la **memoria** es sparse en las cuatro dimensiones (se puede explorar
  hasta 10⁹ sin reservar nada);
- la **proyección** (`view --t N`) muestra la rebanada 3D de una capa t.

Ejemplo de trayectoria:

```
X+ X+ Y+ Z+ T+

(0,0,0,0) → (1,0,0,0) → (2,0,0,0) → (2,1,0,0) → (2,1,1,0) → (2,1,1,1)
```

---

## 4. CLI

```
python 4dlang.py run      examples/hypercube.4d
python 4dlang.py trace    examples/hypercube.4d
python 4dlang.py inspect  examples/hypercube.4d
python 4dlang.py stats    examples/hypercube.4d
python 4dlang.py view     examples/hypercube.4d --t 1
python 4dlang.py reverse  examples/hypercube.4d
python 4dlang.py timeline examples/h_t_independent.4d
python 4dlang.py ca       examples/ca_4d.4dca --steps 10
python 4dlang.py bench
```

Ejemplo:

```
$ python 4dlang.py run examples/hypercube.4d
HALTED
steps=148
pointer=(0, 0, 0, 0)
visited=16
written=16
output=1 1 1 ... 2 2 2 ... 3 3 3 ...
```

Opciones: `--input N` (repetible), `--max-steps N` (por defecto 1.000.000),
`--bounds N` (límite simétrico por coordenada), `view --t N [--z M]`,
`timeline [--z M]`, `ca --steps N --rule B3/S23 --max-cells N`.

### reverse

Ejecución reversible: corre el programa con traza y reconstruye el estado
**inicial exacto** (memoria vacía, puntero en el origen, sin salida,
contadores a cero), verificándolo contra una máquina recién creada:

```
$ python 4dlang.py reverse examples/hypercube.4d
HALTED
steps=148
pointer=(0, 0, 0, 0)
visited=16
written=16
output=1 1 1 ...
reverse: OK
restaurado: mem=0 pointer=(0, 0, 0, 0) output=0 pasos=0 ip=0
```

### timeline

T como tiempo (interpretación observacional): cronología de la memoria por
capas t, de la más antigua a la más reciente, con los valores de cada capa.
No cambia la semántica: T sigue siendo una coordenada isótropa; la lectura
temporal es un experimento de visualización.

### ca

Laboratorio experimental de autómatas celulares 4D: estado = conjunto de
celdas vivas, vecindad de Manhattan 1 (8 vecinos ±x ±y ±z ±t), regla B/S,
memoria sparse, evolución determinista. Detecta extinción y osciladores
(repetición de un estado anterior) y reporta celdas vivas y tocadas.

---

## 5. Ejemplos

| Archivo | Demuestra |
|---|---|
| `a_movement.4d` | Movimiento 4D por la diagonal principal |
| `b_write_four.4d` | Escritura en 4 posiciones (una por eje) |
| `c_return_origin.4d` | Regreso al origen en las 4 dimensiones |
| `d_loop_x.4d` | Bucle usando una coordenada (camina +X hasta un muro) |
| `e_loop_xy.4d` | Bucle usando dos coordenadas (paseo en L) |
| `f_trajectory.4d` | Trayectoria 4D no trivial (escalera diagonal a (3,3,3,3)) |
| `g_pattern.4d` | Patrón en memoria: la cruz 4D (8 vecinos, coordenadas negativas) |
| `h_t_independent.4d` | T independiente: (0,0,0,0)=5 y (0,0,0,1)=7 |
| `fase_valor.4d` | Modelo (coordenada, fase) del quine de Malbolge: la fase vive en el VALOR de una única celda (2→3→2→3→2, ciclo cerrado, 0 diffs) |
| `fase_t.4d` | El mismo autómata con la fase en la coordenada T: misma (x,y,z), distinto t = distinto estado lógico; salida idéntica a fase_valor |
| `hypercube.4d` | Recorre los 16 vértices de un hipercubo {0,1}⁴ por un ciclo Hamiltoniano en código Gray: cada paso cambia exactamente una coordenada. 3 vueltas: 148 pasos, 16 celdas visitadas/escritas, output = 15·1 + 15·2 + 15·3 |
| `ca_4d.4dca` | Semilla del laboratorio CA: un oscilador 4D genuino de periodo 2 (encontrado por búsqueda, cuatro celdas en el hiperplano x=−1) y un bloque 2×2 estable |

---

## 6. Estado de implementación

| Componente | Estado |
|---|---|
| Parser (opcodes, etiquetas, comentarios) | IMPLEMENTED |
| ISA completa (17 opcodes) | IMPLEMENTED |
| Movimiento en X/Y/Z/T | IMPLEMENTED |
| Memoria sparse, lectura/escritura, defaults | IMPLEMENTED |
| Contadores visitadas/escritas | IMPLEMENTED |
| Límites opcionales y error fuera del espacio | IMPLEMENTED |
| Saltos relativos y por etiqueta | IMPLEMENTED |
| IO (`IN`/`OUT`) | IMPLEMENTED |
| Trace (paso, instrucción, opcode, posición, celda antes/después, dirección, vecino de SWAP) | IMPLEMENTED |
| Determinismo (estado, output, pasos, trayectoria, memoria) | IMPLEMENTED |
| Hipercubo 4D (16 vértices, código Gray) | IMPLEMENTED |
| Stats / inspect | IMPLEMENTED |
| Proyección textual por capa t (`view --t N`) | IMPLEMENTED |
| Rejilla 2D dentro de una capa (`view --t N --z M`) | IMPLEMENTED |
| Ejecución reversible (`reverse`, estado inicial exacto verificado) | IMPLEMENTED |
| T como tiempo (observación cronológica por capas: `timeline`) | IMPLEMENTED (interpretación semántica: Fase 2) |
| Autómatas celulares 4D (`ca`, regla B/S, osciladores) | IMPLEMENTED (laboratorio experimental) |
| Benchmark | IMPLEMENTED |
| Visualización 3D gráfica | STUB (solo textual) |
| Múltiples instruction pointers, interacción entre capas T, búsqueda de programas, integración con otros esolangs | UNSUPPORTED (Fase 2) |

Nada se declara 4D de adorno: el puntero, la memoria, la trayectoria y la
proyección son observables directamente.

---

## 7. Limitaciones

- `SWAP` depende de la historia de movimientos (dirección del último paso);
  es determinista pero requiere `trace` para auditar.
- `reverse` necesita la traza completa (corre con `trace=True` internamente);
  la memoria ocupada por la traza es proporcional a los pasos ejecutados.
- La memoria crece con las celdas tocadas: programas que barren regiones
  enormes consumen RAM proporcional a la región (el espacio en sí es infinito).
- `view` es textual; la proyección gráfica 3D está fuera del alcance de la Fase 1.
- No hay macros ni subrutinas: solo saltos relativos y etiquetas.

---

## 8. Fase 2 (parcialmente adelantada)

`reverse`, `timeline` y `ca` ya existen como laboratorio (ver sección 4).
Experimentos futuros sobre la base estable:

- interpretación semántica de T como tiempo (cronología que afecta a la
  ejecución, no solo a la visualización);
- múltiples instruction pointers;
- interacción entre capas T;
- búsqueda de programas (program space exploration);
- integración con otros esolangs.

---

## 9. Tests

```
python tests/test_4dlang.py
```

68 tests: parser, los 17 opcodes, movimiento por eje, memoria sparse,
lectura/escritura, loops, saltos, IO, halt, determinismo (con y sin traza),
coordenadas negativas, coordenadas grandes, límites, trace, hipercubo,
odómetro, stats, CLI, reversión (todos los ejemplos, todos los opcodes,
errores, determinismo) y autómatas celulares (reglas, extinción, bloque
estable, oscilador periodo 2, límite de celdas, determinismo).

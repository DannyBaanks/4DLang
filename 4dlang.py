#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4DLang: esolang experimental con memoria y ejecución en 4 dimensiones.

El modelo computacional vive en Z^4: cada celda de memoria se identifica con
cuatro coordenadas (x, y, z, t) y el puntero del programa recorre ese espacio.
T es una cuarta coordenada independiente e isótropa, NO es tiempo; la
interpretación temporal de T es un experimento de Fase 2 (ver README.md).

Uso:
    python 4dlang.py run examples/hypercube.4d
    python 4dlang.py trace examples/hypercube.4d
    python 4dlang.py inspect examples/hypercube.4d
    python 4dlang.py stats examples/hypercube.4d
    python 4dlang.py view examples/hypercube.4d --t 1
    python 4dlang.py bench
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

AXES = {"X": 0, "Y": 1, "Z": 2, "T": 3}
AXIS_NAME = {0: "X", 1: "Y", 2: "Z", 3: "T"}

MOVES = {f"{a}{s}": (AXES[a], 1 if s == "+" else -1) for a in AXES for s in "+-"}
SIMPLE = {"INC", "DEC", "ZERO", "SWAP", "OUT", "IN", "HALT"}
JUMPS = {"JMP", "JZ", "JNZ"}

DEFAULT_MAX_STEPS = 1_000_000

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


class Instruction:
    __slots__ = ("opcode", "argument", "raw", "text")

    def __init__(self, opcode, argument=None, raw=None, text=None):
        self.opcode = opcode
        self.argument = argument
        self.raw = raw
        self.text = text if text is not None else (
            opcode if raw is None else f"{opcode} {raw}")

    def __repr__(self):
        return f"Instruction({self.opcode!r}, {self.argument!r})"


class Program:
    def __init__(self, instructions, labels):
        self.instructions = instructions
        self.labels = labels

    def __len__(self):
        return len(self.instructions)


def parse(text):
    """Analiza texto 4DLang. Soporta comentarios '#' y ';', varias
    instrucciones por línea y etiquetas 'nombre:' para saltos."""
    tokens = []
    raw_labels = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].split(";", 1)[0].strip()
        for token in line.split():
            if token.endswith(":") and len(token) > 1:
                name = token[:-1].lower()
                if name in raw_labels:
                    raise ValueError(f"etiqueta duplicada: '{name}'")
                raw_labels[name] = len(tokens)
            else:
                tokens.append(token.upper())

    tok_to_instr = {}
    instr_count = 0
    i = 0
    while i < len(tokens):
        tok_to_instr[i] = instr_count
        instr_count += 1
        if tokens[i] in JUMPS:
            i += 2
        else:
            i += 1
    tok_to_instr[len(tokens)] = instr_count

    instructions = []
    pending = []  # (indice_instruccion, opcode, argumento_raw)
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in MOVES:
            instructions.append(Instruction(token))
            i += 1
        elif token in SIMPLE:
            instructions.append(Instruction(token.lower()))
            i += 1
        elif token in JUMPS:
            if i + 1 >= len(tokens):
                raise ValueError(f"'{token}' requiere un argumento (entero o etiqueta)")
            arg = tokens[i + 1]
            instructions.append(Instruction(token.lower(), raw=arg, text=f"{token} {arg}"))
            pending.append((len(instructions) - 1, token.lower(), arg))
            i += 2
        else:
            raise ValueError(f"opcode desconocido: '{token}'")

    for index, opcode, arg in pending:
        if arg.lower() in raw_labels:
            instructions[index].argument = tok_to_instr[raw_labels[arg.lower()]] - index
        else:
            try:
                instructions[index].argument = int(arg)
            except ValueError:
                raise ValueError(f"argumento de salto inválido: '{arg}'")

    labels = {name: tok_to_instr[pos] for name, pos in raw_labels.items()}
    return Program(instructions, labels)


class Machine:
    """Estado mínimo: memoria sparse, IP, puntero (x,y,z,t), registros
    (last_dir, input, output), halted, error, contador de pasos."""

    def __init__(self, program, input_values=(), max_steps=None, bounds=None, trace=False):
        self.program = program
        self.pos = [0, 0, 0, 0]
        self.mem = {}
        self.visited = {(0, 0, 0, 0)}
        self.written = set()
        self.last_dir = (0, 1)
        self.ip = 0
        self.steps = 0
        self.halted = False
        self.error = None
        self.output = []
        self.input = list(input_values)
        self.input_index = 0
        self.max_steps = max_steps
        self.bounds = bounds
        self.trace_mode = trace
        self.trace = []
        self.op_counts = {}

    # -- estado -------------------------------------------------------------
    def key(self):
        return tuple(self.pos)

    def key_offset(self, axis, delta):
        p = list(self.pos)
        p[axis] += delta
        return tuple(p)

    def read(self):
        return self.mem.get(self.key(), 0)

    def write(self, value):
        self.mem[self.key()] = value
        self.written.add(self.key())

    def fail(self, reason):
        self.error = reason
        self.halted = True

    # -- ejecución ----------------------------------------------------------
    def run(self):
        limit = self.max_steps
        while not self.halted:
            if limit is not None and self.steps >= limit:
                self.fail("límite de pasos alcanzado")
                break
            self.step()
        return self

    def step(self):
        if self.halted:
            return
        instructions = self.program.instructions
        if not 0 <= self.ip < len(instructions):
            self.fail("IP fuera del programa")
            return
        instruction = instructions[self.ip]
        ip_before = self.ip
        before_key = self.key()
        cell_before = self.read()
        before_exists = before_key in self.mem
        last_dir_before = self.last_dir
        other = None
        neighbor_before = None
        neighbor_exists = None
        self.op_counts[instruction.opcode] = self.op_counts.get(instruction.opcode, 0) + 1
        self.steps += 1
        next_ip = self.ip + 1

        opcode = instruction.opcode
        if opcode == "halt":
            self.halted = True
        elif opcode == "jmp":
            self._jump(instruction.argument, True)
        elif opcode == "jz":
            self._jump(instruction.argument, self.read() == 0)
        elif opcode == "jnz":
            self._jump(instruction.argument, self.read() != 0)
        elif opcode == "out":
            self.output.append(self.read())
        elif opcode == "in":
            value = 0
            if self.input_index < len(self.input):
                value = self.input[self.input_index]
                self.input_index += 1
            self.write(value)
        elif opcode == "inc":
            self.write(self.read() + 1)
        elif opcode == "dec":
            self.write(self.read() - 1)
        elif opcode == "zero":
            self.write(0)
        elif opcode == "swap":
            axis, delta = self.last_dir
            other = self.key_offset(axis, delta)
            neighbor_before = self.mem.get(other, 0)
            neighbor_exists = other in self.mem
            a = self.read()
            b = neighbor_before
            self.write(b)
            self.mem[other] = a
            self.written.add(other)
        else:  # movimiento
            axis, delta = MOVES[opcode]
            new_value = self.pos[axis] + delta
            if self.bounds is not None and abs(new_value) > self.bounds:
                self.fail(f"fuera de límites: {AXIS_NAME[axis]} llegaría a {new_value}")
            else:
                self.pos[axis] = new_value
                self.last_dir = (axis, delta)
                self.visited.add(self.key())

        if opcode not in ("jmp", "jz", "jnz"):
            self.ip = next_ip

        if self.trace_mode:
            self.trace.append({
                "step": self.steps,
                "ip": ip_before,
                "instruction": instruction.text,
                "opcode": instruction.opcode,
                "position_before": before_key,
                "position_after": self.key(),
                "cell_before": cell_before,
                "cell_after": self.read(),
                "last_dir_before": last_dir_before,
                "last_dir_after": self.last_dir,
                "before_exists": before_exists,
                "neighbor": other,
                "neighbor_before": neighbor_before,
                "neighbor_after": self.mem[other] if other is not None else None,
                "neighbor_exists": neighbor_exists,
            })

    def _jump(self, rel, cond):
        if not cond:
            self.ip += 1
            return
        target = self.ip + rel
        if not 0 <= target < len(self.program.instructions):
            self.fail(f"salto fuera del programa: {target}")
            return
        self.ip = target

    # -- medición -----------------------------------------------------------
    def stats(self):
        xs, ys, zs, ts = zip(*self.visited)
        return {
            "pasos": self.steps,
            "instrucciones": len(self.program.instructions),
            "celdas_unicas": len(self.visited),
            "celdas_memoria": len(self.mem),
            "celdas_escritas": len(self.written),
            "distancia_maxima": max(
                max(abs(x), abs(y), abs(z), abs(t)) for x, y, z, t in self.visited),
            "t_max": max(ts),
            "t_min": min(ts),
            "capas_t": len(set(ts)),
            "tamano_salida": len(self.output),
            "tamano_traza": len(self.trace),
            "opcodes": dict(self.op_counts),
        }

    # -- reversión ----------------------------------------------------------
    def same_state(self, other):
        return (
            self.mem == other.mem and self.pos == other.pos
            and self.output == other.output and self.visited == other.visited
            and self.written == other.written and self.steps == other.steps
            and self.ip == other.ip and self.halted == other.halted
            and self.error == other.error and self.input_index == other.input_index
            and self.last_dir == other.last_dir)

    @staticmethod
    def _restore(m, key, value, existed):
        if existed:
            m.mem[key] = value
        else:
            m.mem.pop(key, None)

    def reverse(self):
        """Ejecución reversible: reconstruye el estado inicial exacto a
        partir de la traza (requiere ejecución previa con trace=True).

        Devuelve (máquina_restaurada, verificado): la máquina restaurada
        debe coincidir campo por campo con una máquina recién creada."""
        if not self.trace:
            raise ValueError("reverse: se necesita una ejecución con trace=True")
        m = Machine(self.program, input_values=self.input,
                    max_steps=self.max_steps, bounds=self.bounds)
        ref = Machine(self.program, input_values=self.input,
                      max_steps=self.max_steps, bounds=self.bounds)
        for entry in reversed(self.trace):
            opcode = entry["opcode"]
            if opcode in ("inc", "dec", "zero", "in"):
                self._restore(m, entry["position_before"],
                              entry["cell_before"], entry["before_exists"])
            elif opcode == "swap":
                self._restore(m, entry["position_before"],
                              entry["cell_before"], entry["before_exists"])
                self._restore(m, entry["neighbor"],
                              entry["neighbor_before"], entry["neighbor_exists"])
            elif opcode in MOVES:
                m.pos = list(entry["position_before"])
                m.last_dir = entry["last_dir_before"]
        return m, m.same_state(ref)


# ---------------------------------------------------------------------------
# Generadores de programas (bench)
# ---------------------------------------------------------------------------
def gen_odometer(n):
    """Odómetro de n bits: recorre las 2^n combinaciones de n contadores
    colocados a lo largo del eje T en (0,0,0,k). El acarreo se propaga de
    contador a contador y el ciclo se cierra volviendo siempre al contador 0."""
    lines = [f"# odómetro de {n} bits; contadores en (0,0,0,k)"]
    lines.append("c0_step:")
    lines.append("  OUT")
    for _ in range(n - 1):
        lines.append("  T+ OUT")
    for _ in range(n - 1):
        lines.append("  T-")
    lines.append("  INC")
    lines.append("  DEC DEC")
    lines.append("  JZ c0_carry")
    lines.append("  INC INC")
    lines.append("  JMP c0_step")
    lines.append("c0_carry:")
    lines.append("  ZERO")
    lines.append("  T+")
    for k in range(1, n):
        lines.append(f"c{k}_step:")
        lines.append("  INC")
        lines.append("  DEC DEC")
        lines.append(f"  JZ c{k}_carry")
        lines.append("  INC INC")
        for _ in range(k):
            lines.append("  T-")
        lines.append("  JMP c0_step")
        lines.append(f"c{k}_carry:")
        lines.append("  ZERO")
        if k + 1 < n:
            lines.append("  T+")
        else:
            lines.append("  HALT")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Laboratorio experimental: autómata celular 4D (Fase 2 adelantada)
# ---------------------------------------------------------------------------
OFFSETS_4D = tuple(
    (dx, dy, dz, dt)
    for dx in (-1, 0, 1) for dy in (-1, 0, 1)
    for dz in (-1, 0, 1) for dt in (-1, 0, 1)
    if abs(dx) + abs(dy) + abs(dz) + abs(dt) == 1)


def parse_rule(spec):
    """Regla B/S, p. ej. 'B3/S23' (nacer con 3 vecinos, vivir con 2 o 3)."""
    spec = spec.upper().strip()
    birth_part, _, survive_part = spec.partition("/")
    births = {int(c) for c in birth_part if c.isdigit()}
    survives = {int(c) for c in survive_part if c.isdigit()}
    if not births and not survives:
        raise ValueError(f"regla inválida: '{spec}'")
    return births, survives


class CellAuto4D:
    """Autómata celular 4D sparse con vecindad de Manhattan 1 (8 vecinos:
    ±x, ±y, ±z, ±t). Estado = conjunto de celdas vivas; evolución
    determinista (orden estable), con detección de extinción y de
    osciladores (repetición de un estado anterior)."""

    def __init__(self, seed, rule="B3/S23", steps=100, max_cells=1_000_000):
        self.births, self.survives = parse_rule(rule)
        self.steps = steps
        self.max_cells = max_cells
        self.live = frozenset(seed)
        self.error = None
        self.history = [self.live]

    @staticmethod
    def _neighbors(cell):
        x, y, z, t = cell
        return ((x + dx, y + dy, z + dz, t + dt) for dx, dy, dz, dt in OFFSETS_4D)

    def step(self):
        consider = set(self.live)
        for cell in self.live:
            consider.update(self._neighbors(cell))
        new = set()
        for cell in sorted(consider):
            n = sum(1 for nb in self._neighbors(cell) if nb in self.live)
            if cell in self.live:
                if n in self.survives:
                    new.add(cell)
            elif n in self.births:
                new.add(cell)
        self.live = frozenset(new)
        self.history.append(self.live)
        if len(new) > self.max_cells:
            self.error = f"límite de celdas alcanzado: {len(new)}"
            return None
        return self.live

    def run(self):
        for _ in range(self.steps):
            if self.error:
                break
            self.step()
        return self.report()

    def report(self):
        counts = [len(g) for g in self.history]
        osc = None
        seen = {}
        for i, g in enumerate(self.history):
            if g in seen:
                osc = (i - seen[g], seen[g])
                break
            seen[g] = i
        touched = {c for g in self.history for c in g}
        return {
            "generaciones": len(self.history) - 1,
            "vivas_iniciales": counts[0],
            "vivas_finales": counts[-1],
            "max_vivas": max(counts),
            "extincion": counts[-1] == 0,
            "oscilador": osc,
            "celdas_tocadas": len(touched),
            "error": self.error,
        }


def load_seed(path):
    """Semilla .4dca: una celda viva por línea, 'x y z t'."""
    seed = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].split(";", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 4:
            raise ValueError(f"semilla inválida (se esperan 4 coordenadas): '{line}'")
        seed.append(tuple(int(p) for p in parts))
    return seed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def load_program(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def print_summary(machine):
    status = "HALTED" if not machine.error else f"ERROR: {machine.error}"
    print(status)
    print(f"steps={machine.steps}")
    print(f"pointer={tuple(machine.pos)}")
    print(f"visited={len(machine.visited)}")
    print(f"written={len(machine.written)}")
    output = " ".join(map(str, machine.output))
    if len(output) > 240:
        output = output[:237] + "..."
    print(f"output={output}")


def make_machine(args, program, trace=False):
    return Machine(
        program,
        input_values=args.input if hasattr(args, "input") else (),
        max_steps=args.max_steps,
        bounds=args.bounds,
        trace=trace,
    )


def cmd_run(args):
    try:
        machine = make_machine(args, load_program(args.program)).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print_summary(machine)
    return 0


def cmd_trace(args):
    try:
        machine = make_machine(args, load_program(args.program), trace=True).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("step\tip\tinstruccion\tposicion_antes\tposicion_despues\tcelda_antes\tcelda_despues")
    for entry in machine.trace:
        print(f"{entry['step']}\t{entry['ip']}\t{entry['instruction']}\t"
              f"{entry['position_before']}\t{entry['position_after']}\t"
              f"{entry['cell_before']}\t{entry['cell_after']}")
    print()
    print_summary(machine)
    return 0


def cmd_inspect(args):
    try:
        program = load_program(args.program)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"archivo: {args.program}")
    print(f"instrucciones: {len(program.instructions)}")
    labels = ", ".join(f"{name}={index}" for name, index in program.labels.items())
    print(f"etiquetas: {labels or '(ninguna)'}")
    print()
    print(" ip   instruccion                opcode     argumento")
    for i, instruction in enumerate(program.instructions):
        arg = str(instruction.argument) if instruction.argument is not None else "-"
        print(f"{i:>3}   {instruction.text:<24}  {instruction.opcode:<9}  {arg}")
    counts = {}
    for instruction in program.instructions:
        counts[instruction.opcode] = counts.get(instruction.opcode, 0) + 1
    print()
    print("opcodes: " + ", ".join(f"{name}={count}" for name, count in counts.items()))
    return 0


def cmd_stats(args):
    try:
        machine = make_machine(args, load_program(args.program), trace=args.trace).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for key, value in machine.stats().items():
        if key == "opcodes":
            print("opcodes=" + ",".join(f"{name}:{count}" for name, count in value.items()))
        else:
            print(f"{key}={value}")
    return 0


def cmd_view(args):
    try:
        machine = make_machine(args, load_program(args.program), trace=True).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    st = machine.stats()
    print(f"Puntero: {tuple(machine.pos)}")
    print(f"Celdas visitadas: {st['celdas_unicas']}")
    print(f"Celdas escritas: {st['celdas_escritas']}")
    print(f"Pasos: {st['pasos']}")
    print(f"Capas T: {st['capas_t']} (t desde {st['t_min']} hasta {st['t_max']})")
    layers = {}
    for (x, y, z, t) in machine.visited:
        layers[t] = layers.get(t, 0) + 1
    print("Visitas por capa t: " + ", ".join(f"t={t}: {n}" for t, n in sorted(layers.items())))
    if args.t is not None:
        cells = sorted(c for c in machine.mem if c[3] == args.t)
        print(f"\nCélulas en t={args.t} ({len(cells)}):")
        for c in cells:
            print(f"  (x,y,z)=({c[0]},{c[1]},{c[2]})  valor={machine.mem[c]}")
        if args.z is not None:
            grid = {(c[0], c[1]): machine.mem[c] for c in cells if c[2] == args.z}
            if grid:
                xs = [p[0] for p in grid]
                ys = [p[1] for p in grid]
                print(f"\nRejilla t={args.t} z={args.z} (filas=y, columnas=x):")
                for y in range(max(ys), min(ys) - 1, -1):
                    row = " ".join(str(grid.get((x, y), ".")) for x in range(min(xs), max(xs) + 1))
                    print(f"  y={y}: {row}")
    return 0


def cmd_reverse(args):
    """Ejecución reversible: corre con traza y reconstruye el estado
    inicial exacto, verificándolo contra una máquina recién creada."""
    try:
        machine = make_machine(args, load_program(args.program), trace=True).run()
        restored, verified = machine.reverse()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print_summary(machine)
    state = ("OK" if verified else "FALLÓ: el estado restaurado no coincide")
    print(f"reverse: {state}")
    print(f"restaurado: mem={len(restored.mem)} pointer={tuple(restored.pos)} "
          f"output={len(restored.output)} pasos={restored.steps} ip={restored.ip}")
    return 0 if verified else 2


def cmd_timeline(args):
    """T como tiempo (observación): cronología de la memoria por capas t,
    de t_min a t_max, con los valores de cada capa."""
    try:
        machine = make_machine(args, load_program(args.program)).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    st = machine.stats()
    print(f"timeline: {st['capas_t']} capas (t desde {st['t_min']} hasta {st['t_max']})")
    for t in sorted({c[3] for c in machine.visited}):
        cells = sorted(c for c in machine.mem if c[3] == t)
        print(f"t={t}: {len(cells)} células")
        for c in cells:
            print(f"  (x,y,z)=({c[0]},{c[1]},{c[2]})  valor={machine.mem[c]}")
        if args.z is not None:
            grid = {(c[0], c[1]): machine.mem[c] for c in cells if c[2] == args.z}
            if grid:
                xs = [p[0] for p in grid]
                ys = [p[1] for p in grid]
                print(f"  rejilla z={args.z} (filas=y, columnas=x):")
                for y in range(max(ys), min(ys) - 1, -1):
                    row = " ".join(str(grid.get((x, y), "."))
                                   for x in range(min(xs), max(xs) + 1))
                    print(f"    y={y}: {row}")
    return 0


def cmd_ca(args):
    try:
        report = CellAuto4D(
            load_seed(args.seed), rule=args.rule, steps=args.steps,
            max_cells=args.max_cells).run()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    osc = report["oscilador"]
    print(f"regla={args.rule} generaciones={report['generaciones']}")
    print(f"vivas iniciales={report['vivas_iniciales']} "
          f"finales={report['vivas_finales']} max={report['max_vivas']}")
    print(f"oscilador={'no' if osc is None else f'periodo {osc[0]} desde generación {osc[1]}'}")
    print(f"extincion={'si' if report['extincion'] else 'no'}")
    print(f"celdas_tocadas={report['celdas_tocadas']}")
    if report["error"]:
        print(f"error={report['error']}")
    return 0


def cmd_bench(args):
    here = Path(__file__).resolve().parent
    cases = [
        ("pequeña (hipercubo, con traza)",
         parse((here / "examples" / "hypercube.4d").read_text(encoding="utf-8")), True),
        ("media (odómetro de 12 bits)", parse(gen_odometer(12)), False),
        (f"grande (caminata de {args.steps} pasos)",
         parse(" ".join(["X+ INC"] * args.steps)), False),
    ]
    for name, program, trace in cases:
        machine = Machine(program, max_steps=None, trace=trace)
        start = time.perf_counter()
        machine.run()
        elapsed = time.perf_counter() - start
        st = machine.stats()
        rate = machine.steps / elapsed if elapsed > 0 else 0.0
        print(f"[{name}]")
        print(f"  steps={st['pasos']}")
        print(f"  celdas_unicas={st['celdas_unicas']}")
        print(f"  celdas_memoria={st['celdas_memoria']}")
        print(f"  distancia_maxima={st['distancia_maxima']}")
        print(f"  t_max={st['t_max']}")
        print(f"  tamano_traza={st['tamano_traza']}")
        print(f"  tiempo={elapsed:.3f}s  instr/s={rate:,.0f}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="4dlang", description="Esolang experimental con memoria 4D (x, y, z, t).")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("run", "trace", "inspect", "stats", "reverse", "timeline"):
        p = sub.add_parser(name)
        p.add_argument("program", help="archivo .4d")
        p.add_argument("--input", action="append", type=int, default=[],
                       help="valor de entrada (repetible)")
        p.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS,
                       help="límite de pasos (por defecto %(default)s)")
        p.add_argument("--bounds", type=int, default=None,
                       help="límite simétrico |coordenada| <= N")
        if name == "stats":
            p.add_argument("--trace", action="store_true",
                           help="medir también el tamaño de la traza")
        if name == "timeline":
            p.add_argument("--z", type=int, default=None,
                           help="rejilla 2D dentro de cada capa (plano z)")

    p = sub.add_parser("view")
    p.add_argument("program", help="archivo .4d")
    p.add_argument("--t", type=int, default=None, help="proyección: capa t")
    p.add_argument("--z", type=int, default=None, help="capa z dentro de la proyección")
    p.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    p.add_argument("--bounds", type=int, default=None)

    p = sub.add_parser("ca")
    p.add_argument("seed", help="archivo .4dca (semilla del autómata)")
    p.add_argument("--steps", type=int, default=100,
                   help="generaciones (por defecto %(default)s)")
    p.add_argument("--rule", default="B3/S23",
                   help="regla B/S (por defecto %(default)s)")
    p.add_argument("--max-cells", type=int, default=1_000_000,
                   help="límite de celdas vivas (por defecto %(default)s)")

    p = sub.add_parser("bench")
    p.add_argument("--steps", type=int, default=200_000,
                   help="pasos del caso grande (por defecto %(default)s)")

    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "trace":
        return cmd_trace(args)
    if args.command == "inspect":
        return cmd_inspect(args)
    if args.command == "stats":
        return cmd_stats(args)
    if args.command == "view":
        return cmd_view(args)
    if args.command == "reverse":
        return cmd_reverse(args)
    if args.command == "timeline":
        return cmd_timeline(args)
    if args.command == "ca":
        return cmd_ca(args)
    if args.command == "bench":
        return cmd_bench(args)
    parser.error(f"comando desconocido: {args.command}")


if __name__ == "__main__":
    sys.exit(main())

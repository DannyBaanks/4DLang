# -*- coding: utf-8 -*-
"""Suite de tests de 4DLang: parser, opcodes, memoria sparse, saltos, IO,
determinismo, límites, traza, hipercubo, stats y CLI."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("fourie", ROOT / "4dlang.py")
four = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(four)

EX = ROOT / "examples"


def run_src(src, **kwargs):
    return four.Machine(four.parse(src), **kwargs).run()


def all_coords_01(positions):
    return all(x in (0, 1) and y in (0, 1) and z in (0, 1) and t in (0, 1)
               for x, y, z, t in positions)


def flips_one_coordinate(a, b):
    diffs = [abs(av - bv) for av, bv in zip(a, b)]
    return sorted(diffs) == [0, 0, 0, 1]


def cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "4dlang.py"), *args],
        capture_output=True, text=True, cwd=str(ROOT),
        encoding="utf-8", errors="replace")


class ParserTests(unittest.TestCase):
    def test_parse_counts(self):
        src = "X+ Y+ Z+ T+ X- Y- Z- T- INC DEC ZERO SWAP JMP 0 JZ -2 JNZ 3 HALT OUT IN"
        program = four.parse(src)
        self.assertEqual(len(program.instructions), 18)
        self.assertEqual(program.instructions[0].opcode, "X+")
        self.assertEqual(program.instructions[12].opcode, "jmp")
        self.assertEqual(program.instructions[12].argument, 0)
        self.assertEqual(program.instructions[13].argument, -2)

    def test_parse_case_insensitive(self):
        program = four.parse("x+ inc halt")
        self.assertEqual(program.instructions[0].opcode, "X+")
        self.assertEqual(program.instructions[1].opcode, "inc")

    def test_parse_comments(self):
        program = four.parse("X+ # comentario\n; otro comentario\nINC HALT")
        self.assertEqual(len(program.instructions), 3)

    def test_parse_labels(self):
        program = four.parse("ZERO JZ fin INC fin: HALT")
        self.assertEqual(len(program.instructions), 4)
        self.assertEqual(program.labels, {"fin": 3})
        self.assertEqual(program.instructions[1].argument, 2)

    def test_parse_labels_after_jumps(self):
        program = four.parse("JMP meta INC JMP otra meta: INC otra: HALT")
        self.assertEqual(len(program.instructions), 5)
        self.assertEqual(program.labels, {"meta": 3, "otra": 4})
        self.assertEqual(program.instructions[0].argument, 3)
        self.assertEqual(program.instructions[2].argument, 2)

    def test_parse_unknown_opcode(self):
        with self.assertRaises(ValueError):
            four.parse("FOO HALT")

    def test_parse_jump_missing_argument(self):
        with self.assertRaises(ValueError):
            four.parse("JMP")

    def test_parse_jump_bad_argument(self):
        with self.assertRaises(ValueError):
            four.parse("JMP xyz")

    def test_parse_duplicate_label(self):
        with self.assertRaises(ValueError):
            four.parse("a: INC a: HALT")

    def test_parse_unknown_label(self):
        with self.assertRaises(ValueError):
            four.parse("JMP inexistente")

    def test_parse_empty(self):
        program = four.parse("")
        self.assertEqual(len(program.instructions), 0)


class OpcodeTests(unittest.TestCase):
    def test_moves_all_axes(self):
        self.assertEqual(run_src("X+ HALT").pos, [1, 0, 0, 0])
        self.assertEqual(run_src("Y+ HALT").pos, [0, 1, 0, 0])
        self.assertEqual(run_src("Z+ HALT").pos, [0, 0, 1, 0])
        self.assertEqual(run_src("T+ HALT").pos, [0, 0, 0, 1])
        self.assertEqual(run_src("X- HALT").pos, [-1, 0, 0, 0])
        self.assertEqual(run_src("Y- HALT").pos, [0, -1, 0, 0])
        self.assertEqual(run_src("Z- HALT").pos, [0, 0, -1, 0])
        self.assertEqual(run_src("T- HALT").pos, [0, 0, 0, -1])

    def test_inc_dec_zero(self):
        machine = run_src("INC INC DEC ZERO DEC HALT")
        self.assertEqual(machine.mem[(0, 0, 0, 0)], -1)

    def test_swap(self):
        machine = run_src("X+ INC X- X- INC X+ SWAP HALT")
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 1)
        self.assertEqual(machine.mem[(1, 0, 0, 0)], 0)
        self.assertEqual(machine.mem[(-1, 0, 0, 0)], 1)

    def test_swap_default_direction(self):
        machine = run_src("INC SWAP HALT")
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 0)
        self.assertEqual(machine.mem[(1, 0, 0, 0)], 1)

    def test_jump_and_conditional_jumps(self):
        machine = run_src("ZERO JZ salta INC salta: INC OUT HALT")
        self.assertEqual(machine.output, [1])
        machine = run_src("INC JNZ salta DEC salta: OUT HALT")
        self.assertEqual(machine.output, [1])

    def test_halt(self):
        machine = run_src("INC HALT INC HALT")
        self.assertTrue(machine.halted)
        self.assertIsNone(machine.error)
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 1)

    def test_out(self):
        machine = run_src("INC OUT ZERO OUT DEC OUT HALT")
        self.assertEqual(machine.output, [1, 0, -1])

    def test_in(self):
        machine = run_src("IN IN OUT HALT", input_values=[3, 5])
        self.assertEqual(machine.output, [5])
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 5)

    def test_in_empty_input(self):
        machine = run_src("IN HALT")
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 0)

    def test_negative_coordinates(self):
        machine = run_src("X- Y- Z- T- INC HALT")
        self.assertEqual(machine.pos, [-1, -1, -1, -1])
        self.assertEqual(machine.mem[(-1, -1, -1, -1)], 1)

    def test_large_coordinates(self):
        machine = four.Machine(four.parse("X+ HALT"))
        machine.pos[0] = 10 ** 9
        machine.run()
        self.assertEqual(tuple(machine.pos), (10 ** 9 + 1, 0, 0, 0))

    def test_sparse_memory(self):
        machine = run_src("X+ INC Y+ INC Z+ INC T+ INC HALT")
        self.assertEqual(len(machine.mem), 4)
        self.assertIsNone(machine.mem.get((5, 5, 5, 5)))

    def test_visited_written_counts(self):
        machine = run_src("X+ X+ X+ X- INC X- INC HALT")
        self.assertEqual(machine.visited,
                         {(0, 0, 0, 0), (1, 0, 0, 0), (2, 0, 0, 0), (3, 0, 0, 0)})
        self.assertEqual(machine.written, {(2, 0, 0, 0), (1, 0, 0, 0)})

    def test_bounds_error(self):
        machine = run_src("X+ X+ HALT", bounds=1)
        self.assertIsNotNone(machine.error)
        self.assertIn("fuera de límites", machine.error)

    def test_jump_out_of_program(self):
        machine = run_src("JMP 50")
        self.assertIsNotNone(machine.error)
        self.assertIn("salto fuera", machine.error)

    def test_step_limit(self):
        machine = run_src("X+ JMP -1", max_steps=5)
        self.assertIsNotNone(machine.error)
        self.assertIn("límite de pasos", machine.error)
        self.assertEqual(machine.steps, 5)

    def test_trace_fields(self):
        machine = run_src("INC X+ DEC HALT", trace=True)
        self.assertEqual(len(machine.trace), 4)
        required = {
            "step", "ip", "instruction", "opcode",
            "position_before", "position_after",
            "cell_before", "cell_after",
            "last_dir_before", "last_dir_after",
            "before_exists",
            "neighbor", "neighbor_before", "neighbor_after", "neighbor_exists",
        }
        for entry in machine.trace:
            self.assertEqual(set(entry), required)
        self.assertEqual(machine.trace[0]["cell_before"], 0)
        self.assertEqual(machine.trace[0]["cell_after"], 1)
        self.assertEqual(machine.trace[1]["position_before"], (0, 0, 0, 0))
        self.assertEqual(machine.trace[1]["position_after"], (1, 0, 0, 0))

    def test_trace_swap_neighbor(self):
        machine = run_src("X+ INC SWAP HALT", trace=True)
        swap = machine.trace[2]
        self.assertEqual(swap["opcode"], "swap")
        self.assertEqual(swap["neighbor"], (2, 0, 0, 0))
        self.assertEqual(swap["neighbor_before"], 0)
        self.assertEqual(swap["neighbor_after"], 1)
        self.assertIsNone(machine.trace[0]["neighbor"])

    def test_determinism(self):
        src = EX.joinpath("hypercube.4d").read_text(encoding="utf-8")
        program = four.parse(src)
        a = four.Machine(program).run()
        b = four.Machine(program).run()
        self.assertEqual(a.stats(), b.stats())
        self.assertEqual(a.output, b.output)
        self.assertEqual(sorted(a.mem.items()), sorted(b.mem.items()))

    def test_determinism_with_trace(self):
        src = EX.joinpath("hypercube.4d").read_text(encoding="utf-8")
        program = four.parse(src)
        a = four.Machine(program, trace=True).run()
        b = four.Machine(program, trace=True).run()
        self.assertEqual(a.trace, b.trace)


class HypercubeTests(unittest.TestCase):
    def setUp(self):
        self.machine = run_src(EX.joinpath("hypercube.4d").read_text(encoding="utf-8"),
                               trace=True)

    def test_hypercube_runs(self):
        self.assertTrue(self.machine.halted)
        self.assertIsNone(self.machine.error)
        self.assertEqual(self.machine.steps, 148)

    def test_hypercube_vertices(self):
        positions = {(0, 0, 0, 0)}
        for entry in self.machine.trace:
            positions.add(entry["position_after"])
        self.assertEqual(len(positions), 16)
        self.assertTrue(all_coords_01(positions))

    def test_hypercube_trajectory(self):
        seen = {(0, 0, 0, 0)}
        previous = (0, 0, 0, 0)
        for entry in self.machine.trace:
            current = entry["position_after"]
            if entry["instruction"] in four.MOVES:
                self.assertTrue(flips_one_coordinate(previous, current))
                previous = current
                seen.add(current)
        self.assertEqual(len(seen), 16)

    def test_hypercube_output(self):
        self.assertEqual(self.machine.output, [1] * 15 + [2] * 15 + [3] * 15)

    def test_hypercube_stats(self):
        st = self.machine.stats()
        self.assertEqual(st["celdas_unicas"], 16)
        self.assertEqual(st["celdas_memoria"], 16)
        self.assertEqual(st["celdas_escritas"], 16)
        self.assertEqual(st["distancia_maxima"], 1)
        self.assertEqual(st["t_max"], 1)
        self.assertEqual(st["t_min"], 0)
        self.assertEqual(st["capas_t"], 2)


class ExampleTests(unittest.TestCase):
    def test_a_movement(self):
        machine = run_src(EX.joinpath("a_movement.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.pos, [1, 1, 1, 1])
        self.assertEqual(machine.stats()["celdas_unicas"], 5)

    def test_b_write_four(self):
        machine = run_src(EX.joinpath("b_write_four.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.written,
                         {(1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 1, 0), (1, 1, 1, 1)})
        self.assertEqual(set(machine.mem.values()), {1})

    def test_c_return_origin(self):
        machine = run_src(EX.joinpath("c_return_origin.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.pos, [0, 0, 0, 0])
        self.assertEqual(machine.stats()["celdas_unicas"], 5)

    def test_d_loop_x(self):
        machine = run_src(EX.joinpath("d_loop_x.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.output, [1, 1, 1, 1])
        self.assertEqual(machine.pos, [5, 0, 0, 0])
        self.assertEqual(machine.stats()["celdas_unicas"], 6)
        self.assertEqual(machine.stats()["celdas_escritas"], 5)

    def test_e_loop_xy(self):
        machine = run_src(EX.joinpath("e_loop_xy.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.pos, [0, 0, 0, 0])
        self.assertEqual(machine.written,
                         {(1, 0, 0, 0), (1, 1, 0, 0), (0, 0, 0, 0)})

    def test_f_trajectory(self):
        machine = run_src(EX.joinpath("f_trajectory.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.pos, [3, 3, 3, 3])
        self.assertEqual(machine.stats()["celdas_unicas"], 13)
        self.assertEqual(machine.stats()["distancia_maxima"], 3)

    def test_g_pattern(self):
        machine = run_src(EX.joinpath("g_pattern.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.pos, [0, 0, 0, 0])
        expected = {(1, 0, 0, 0), (-1, 0, 0, 0), (0, 1, 0, 0), (0, -1, 0, 0),
                    (0, 0, 1, 0), (0, 0, -1, 0), (0, 0, 0, 1), (0, 0, 0, -1)}
        self.assertEqual(machine.written, expected)
        self.assertEqual(set(machine.mem.values()), {1})

    def test_h_t_independent(self):
        machine = run_src(EX.joinpath("h_t_independent.4d").read_text(encoding="utf-8"))
        self.assertEqual(machine.output, [7])
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 5)
        self.assertEqual(machine.mem[(0, 0, 0, 1)], 7)


class PhaseModelTests(unittest.TestCase):
    """El modelo (coordenada, fase) del quine de Malbolge trasladado a 4DLang:
    la misma celda espacial revisitada tras el ciclo W es un estado logico
    distinto. Dos codificaciones equivalentes: fase en el VALOR (como
    Malbolge, donde no hay cuarta coordenada) y fase en T (nativa)."""

    def test_fase_valor_runs(self):
        machine = run_src(EX.joinpath("fase_valor.4d").read_text(encoding="utf-8"))
        self.assertTrue(machine.halted)
        self.assertIsNone(machine.error)
        self.assertEqual(machine.output, [3, 2, 3, 2])

    def test_fase_valor_phase_in_values(self):
        machine = run_src(EX.joinpath("fase_valor.4d").read_text(encoding="utf-8"))
        st = machine.stats()
        self.assertEqual(machine.written, {(0, 0, 0, 0)})
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 2)
        self.assertEqual(st["capas_t"], 1)
        self.assertEqual(st["t_max"], 0)

    def test_fase_valor_rmw_previo_no_cero(self):
        machine = run_src(EX.joinpath("fase_valor.4d").read_text(encoding="utf-8"),
                         trace=True)
        phase_writes = [e for e in machine.trace
                        if e["opcode"] in ("inc", "dec") and e["ip"] >= 2]
        self.assertEqual(len(phase_writes), 4)
        for entry in phase_writes:
            self.assertNotEqual(entry["cell_before"], 0)

    def test_fase_valor_cycle_closes(self):
        machine = run_src(EX.joinpath("fase_valor.4d").read_text(encoding="utf-8"),
                         trace=True)
        self.assertEqual(machine.trace[-1]["ip"], 21)

    def test_fase_t_runs(self):
        machine = run_src(EX.joinpath("fase_t.4d").read_text(encoding="utf-8"))
        self.assertTrue(machine.halted)
        self.assertIsNone(machine.error)
        self.assertEqual(machine.output, [3, 2, 3, 2])

    def test_fase_t_phase_in_coordinate(self):
        machine = run_src(EX.joinpath("fase_t.4d").read_text(encoding="utf-8"))
        st = machine.stats()
        self.assertEqual(machine.written,
                         {(0, 0, 0, 0), (0, 0, 0, 1), (0, 0, 0, 2),
                          (0, 0, 0, 3), (0, 0, 0, 4)})
        self.assertEqual(machine.mem[(0, 0, 0, 0)], 2)
        self.assertEqual(machine.mem[(0, 0, 0, 1)], 3)
        self.assertEqual(machine.mem[(0, 0, 0, 2)], 2)
        self.assertEqual(machine.mem[(0, 0, 0, 3)], 3)
        self.assertEqual(machine.mem[(0, 0, 0, 4)], 2)
        self.assertEqual(st["capas_t"], 5)
        self.assertEqual(st["t_max"], 4)

    def test_fase_t_cycle_closes(self):
        machine = run_src(EX.joinpath("fase_t.4d").read_text(encoding="utf-8"),
                         trace=True)
        self.assertEqual(machine.trace[-1]["ip"], 35)

    def test_fase_duality_output_identical(self):
        value = run_src(EX.joinpath("fase_valor.4d").read_text(encoding="utf-8"))
        coord = run_src(EX.joinpath("fase_t.4d").read_text(encoding="utf-8"))
        self.assertEqual(value.output, coord.output)
        self.assertEqual(value.halted, coord.halted)
        self.assertIsNone(value.error)
        self.assertIsNone(coord.error)


class StatsAndCliTests(unittest.TestCase):
    def test_stats(self):
        machine = run_src("X+ X+ Y+ INC X- HALT")
        st = machine.stats()
        self.assertEqual(st["pasos"], 6)
        self.assertEqual(st["celdas_unicas"], 5)
        self.assertEqual(st["celdas_memoria"], 1)
        self.assertEqual(st["distancia_maxima"], 2)
        self.assertEqual(st["capas_t"], 1)
        self.assertIn("inc", st["opcodes"])

    def test_gen_odometer(self):
        program = four.parse(four.gen_odometer(4))
        machine = four.Machine(program).run()
        self.assertIsNone(machine.error)
        self.assertEqual(len(machine.output), 4 * 16)
        groups = [tuple(machine.output[i:i + 4]) for i in range(0, len(machine.output), 4)]
        self.assertEqual(len(set(groups)), 16)
        self.assertEqual(machine.stats()["capas_t"], 4)

    def test_cli_run(self):
        result = cli("run", str(EX / "hypercube.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("HALTED", result.stdout)
        self.assertIn("steps=148", result.stdout)
        self.assertIn("pointer=(0, 0, 0, 0)", result.stdout)

    def test_cli_trace(self):
        result = cli("trace", str(EX / "a_movement.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("posicion_antes", result.stdout)

    def test_cli_inspect(self):
        result = cli("inspect", str(EX / "hypercube.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("instrucciones: 52", result.stdout)
        self.assertIn("tour=3", result.stdout)

    def test_cli_stats(self):
        result = cli("stats", str(EX / "hypercube.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("pasos=148", result.stdout)
        self.assertIn("celdas_unicas=16", result.stdout)

    def test_cli_view(self):
        result = cli("view", str(EX / "hypercube.4d"), "--t", "0")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Células en t=0 (8)", result.stdout)

    def test_cli_bench(self):
        result = cli("bench", "--steps", "5000")
        self.assertEqual(result.returncode, 0)
        self.assertIn("[pequeña", result.stdout)
        self.assertIn("[media", result.stdout)
        self.assertIn("[grande", result.stdout)
        self.assertIn("instr/s", result.stdout)


class ReverseTests(unittest.TestCase):
    """Ejecución reversible: a partir de la traza se reconstruye el estado
    inicial exacto (memoria, puntero, salida, contadores)."""

    def test_reverse_requires_trace(self):
        machine = run_src("INC HALT")
        with self.assertRaises(ValueError):
            machine.reverse()

    def test_reverse_all_examples(self):
        for path in sorted(EX.glob("*.4d")):
            machine = run_src(path.read_text(encoding="utf-8"), trace=True)
            self.assertTrue(machine.halted)
            self.assertIsNone(machine.error)
            restored, verified = machine.reverse()
            self.assertTrue(verified, f"reverse no restaura {path.name}")
            self.assertEqual(restored.mem, {})
            self.assertEqual(restored.pos, [0, 0, 0, 0])
            self.assertEqual(restored.output, [])
            self.assertEqual(restored.visited, {(0, 0, 0, 0)})
            self.assertEqual(restored.written, set())
            self.assertEqual(restored.steps, 0)
            self.assertEqual(restored.ip, 0)
            self.assertEqual(restored.last_dir, (0, 1))

    def test_reverse_all_opcodes(self):
        src = ("IN IN OUT INC DEC ZERO X+ SWAP X- OUT "
               "JZ salta INC salta: OUT JMP fin fin: HALT")
        machine = run_src(src, input_values=[3, 5], trace=True)
        self.assertTrue(machine.halted)
        self.assertIsNone(machine.error)
        restored, verified = machine.reverse()
        self.assertTrue(verified)
        self.assertEqual(restored.mem, {})
        self.assertEqual(restored.pos, [0, 0, 0, 0])
        self.assertEqual(restored.output, [])

    def test_reverse_error_run(self):
        machine = run_src("X+ X+ HALT", bounds=1, trace=True)
        self.assertIsNotNone(machine.error)
        restored, verified = machine.reverse()
        self.assertTrue(verified)
        self.assertEqual(restored.pos, [0, 0, 0, 0])

    def test_cli_reverse(self):
        result = cli("reverse", str(EX / "hypercube.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("HALTED", result.stdout)
        self.assertIn("reverse: OK", result.stdout)
        self.assertIn("mem=0 pointer=(0, 0, 0, 0)", result.stdout)

    def test_reverse_deterministic(self):
        machine = run_src(EX.joinpath("hypercube.4d").read_text(encoding="utf-8"),
                          trace=True)
        a, va = machine.reverse()
        b, vb = machine.reverse()
        self.assertTrue(va and vb)
        self.assertTrue(a.same_state(b))


class TimelineTests(unittest.TestCase):
    def test_cli_timeline(self):
        result = cli("timeline", str(EX / "h_t_independent.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("timeline: 2 capas", result.stdout)
        self.assertIn("t=0", result.stdout)
        self.assertIn("valor=5", result.stdout)
        self.assertIn("t=1", result.stdout)
        self.assertIn("valor=7", result.stdout)

    def test_cli_timeline_grid(self):
        result = cli("timeline", str(EX / "g_pattern.4d"), "--z", "0")
        self.assertEqual(result.returncode, 0)
        self.assertIn("rejilla z=0", result.stdout)
        self.assertIn("y=1:", result.stdout)

    def test_cli_timeline_hypercube(self):
        result = cli("timeline", str(EX / "hypercube.4d"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("timeline: 2 capas", result.stdout)
        self.assertIn("t=0: 8 células", result.stdout)
        self.assertIn("t=1: 8 células", result.stdout)


class CellularAutomatonTests(unittest.TestCase):
    SEED = [
        (-1, -1, -1, -1), (-1, -1, 0, 0), (-1, 0, -1, 0), (-1, 0, 0, -1),
        (5, 0, 0, 0), (6, 0, 0, 0), (5, 1, 0, 0), (6, 1, 0, 0),
    ]

    def test_parse_rule(self):
        self.assertEqual(four.parse_rule("B3/S23"), ({3}, {2, 3}))
        self.assertEqual(four.parse_rule("B12/S1"), ({1, 2}, {1}))
        with self.assertRaises(ValueError):
            four.parse_rule("xyz")

    def test_single_cell_extinct(self):
        report = four.CellAuto4D([(0, 0, 0, 0)], steps=2).run()
        self.assertTrue(report["extincion"])
        self.assertEqual(report["vivas_finales"], 0)

    def test_block_stable(self):
        seed = [(5, 0, 0, 0), (6, 0, 0, 0), (5, 1, 0, 0), (6, 1, 0, 0)]
        report = four.CellAuto4D(seed, steps=5).run()
        self.assertFalse(report["extincion"])
        self.assertEqual(report["vivas_finales"], 4)

    def test_oscillator_period2(self):
        report = four.CellAuto4D(self.SEED, steps=10).run()
        self.assertFalse(report["extincion"])
        self.assertEqual(report["oscilador"], (2, 0))
        self.assertEqual(report["vivas_iniciales"], 8)
        self.assertEqual(report["vivas_finales"], 8)
        self.assertEqual(report["celdas_tocadas"], 12)

    def test_max_cells_error(self):
        seed = [(x, 0, 0, 0) for x in range(30)]
        report = four.CellAuto4D(seed, steps=10, max_cells=25).run()
        self.assertIsNotNone(report["error"])
        self.assertIn("límite de celdas", report["error"])
        self.assertEqual(report["generaciones"], 1)
        self.assertEqual(report["vivas_finales"], 28)

    def test_ca_determinism(self):
        a = four.CellAuto4D(self.SEED, steps=10).run()
        b = four.CellAuto4D(self.SEED, steps=10).run()
        self.assertEqual(a, b)

    def test_cli_ca(self):
        result = cli("ca", str(EX / "ca_4d.4dca"), "--steps", "10")
        self.assertEqual(result.returncode, 0)
        self.assertIn("regla=B3/S23", result.stdout)
        self.assertIn("oscilador=periodo 2", result.stdout)
        self.assertIn("extincion=no", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

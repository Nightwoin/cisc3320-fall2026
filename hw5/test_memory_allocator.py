import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from memory_allocator import MemoryAllocator, POLICIES, run_trace, run_command

ROOT = Path(__file__).resolve().parent


class AllocatorTests(unittest.TestCase):
    def test_nine_step_trace_all_policies(self):
        expected = {
            "first-fit": (200, 650, [(480, 500), (750, 1000)], 250),
            "best-fit": (200, 650, [(480, 500), (750, 1000)], 250),
            "worst-fit": (650, 200, [(300, 500), (930, 1000)], 200),
        }
        lines = (ROOT / "workload.txt").read_text().splitlines()
        for policy in POLICIES:
            with self.subTest(policy=policy):
                with redirect_stdout(io.StringIO()) as output:
                    a = run_trace(lines, 1000, policy)
                e, f, holes, largest = expected[policy]
                self.assertEqual(a.allocated["E"][0], e)
                self.assertEqual(a.allocated["F"][0], f)
                self.assertNotIn("G", a.allocated)
                self.assertIn("out of memory", output.getvalue())
                self.assertEqual(a.free_list, holes)
                s = a.stats()
                self.assertEqual((s["used"], s["free"], s["holes"], s["largest_hole"]),
                                 (730, 270, 2, largest))
                self.assertAlmostEqual(s["fragmentation"], 1 - largest / 270)
                self.assertTrue(a.check())

    def test_first_fit_every_step(self):
        a = MemoryAllocator()
        steps = [
            (a.alloc, ("A", 200), [(200, 1000)]),
            (a.alloc, ("B", 300), [(500, 1000)]),
            (a.alloc, ("C", 150), [(650, 1000)]),
            (a.alloc, ("D", 100), [(750, 1000)]),
            (a.free, ("B",), [(200, 500), (750, 1000)]),
            (a.free, ("D",), [(200, 500), (650, 1000)]),
            (a.alloc, ("E", 280), [(480, 500), (650, 1000)]),
            (a.alloc, ("F", 100), [(480, 500), (750, 1000)]),
        ]
        for operation, args, expected in steps:
            operation(*args)
            self.assertEqual(a.free_list, expected)
            self.assertTrue(a.check())
        self.assert_unchanged(a, MemoryError, "out of memory", a.alloc, "G", 260)

    def test_illustrative_output(self):
        a = MemoryAllocator()
        for name, size in (("A", 200), ("B", 300), ("C", 150)):
            a.alloc(name, size)
        a.free("B")
        s = a.stats()
        self.assertEqual((s["used"], s["free"], s["holes"], s["largest_hole"]),
                         (350, 650, 2, 350))
        self.assertAlmostEqual(s["fragmentation"], 1 - 350 / 650)
        self.assertEqual(a.free_list, [(200, 500), (650, 1000)])

    def test_exact_fit_and_full_memory(self):
        a = MemoryAllocator(10)
        self.assertEqual(a.alloc("A", 10), 0)
        self.assertEqual(a.free_list, [])
        self.assertEqual(a.stats()["fragmentation"], 0)
        self.assert_unchanged(a, MemoryError, "out of memory", a.alloc, "B", 1)
        a.free("A")
        self.assertEqual(a.free_list, [(0, 10)])

    def test_coalesce_both_sides(self):
        a = MemoryAllocator(100)
        for name in ("A", "B", "C"):
            a.alloc(name, 20)
        a.free("A")
        a.free("C")
        a.free("B")
        self.assertEqual(a.free_list, [(0, 100)])

    def assert_unchanged(self, a, exception, message, operation, *args):
        before = (a.free_list[:], a.allocated.copy(), a.freed_names.copy(), a.stats())
        with self.assertRaisesRegex(exception, message):
            operation(*args)
        self.assertEqual((a.free_list, a.allocated, a.freed_names, a.stats()), before)
        self.assertTrue(a.check())

    def test_errors_leave_state_unchanged(self):
        a = MemoryAllocator(100)
        a.alloc("A", 30)
        self.assert_unchanged(a, ValueError, "duplicate name", a.alloc, "A", 10)
        self.assert_unchanged(a, ValueError, "positive integer", a.alloc, "B", 0)
        self.assert_unchanged(a, ValueError, "positive integer", a.alloc, "B", -1)
        self.assert_unchanged(a, MemoryError, "out of memory", a.alloc, "B", 101)
        self.assert_unchanged(a, ValueError, "unknown name", a.free, "missing")
        a.free("A")
        self.assert_unchanged(a, ValueError, "double free", a.free, "A")
        a.alloc("A", 10)
        self.assertEqual(a.free("A"), (0, 10))

    def test_policy_switch_and_map(self):
        a = MemoryAllocator()
        a.alloc("A", 200)
        a.alloc("B", 300)
        a.alloc("C", 150)
        a.free("B")
        with redirect_stdout(io.StringIO()) as output:
            run_command(a, "policy worst")
            run_command(a, "alloc D 280")
            run_command(a, "map")
            run_command(a, "stats")
        self.assertEqual(a.policy, "worst-fit")
        self.assertEqual(a.allocated["D"], (650, 930))
        self.assertEqual(a.memory_map(), [
            (0, 200, "used", "A"), (200, 500, "free", None),
            (500, 650, "used", "C"), (650, 930, "used", "D"),
            (930, 1000, "free", None),
        ])
        self.assertIn("[200,500) 300 bytes: FREE", output.getvalue())

    def test_ties_use_lowest_address(self):
        for policy in POLICIES:
            a = MemoryAllocator(100, policy)
            for name in ("A", "B", "C", "D"):
                a.alloc(name, 25)
            a.free("A")
            a.free("C")
            self.assertEqual(a.alloc("E", 20), 0)

    def test_compaction(self):
        a = MemoryAllocator(100)
        a.alloc("A", 20)
        a.alloc("B", 20)
        a.alloc("C", 20)
        a.free("B")
        self.assertEqual(a.compact(), 20)
        self.assertEqual(a.allocated["C"], (20, 40))
        self.assertEqual(a.free_list, [(40, 100)])
        self.assertTrue(a.check())


if __name__ == "__main__":
    unittest.main()

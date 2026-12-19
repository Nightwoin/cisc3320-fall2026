"""CISC 3320 HW5: simulated heap allocator."""

import argparse
import threading
from pathlib import Path

POLICIES = ("first-fit", "best-fit", "worst-fit")


class MemoryAllocator:
    def __init__(self, size=1000, policy="first-fit"):
        if not isinstance(size, int) or size <= 0:
            raise ValueError("pool size must be a positive integer")
        self.size = size
        self.lock = threading.RLock()
        self.set_policy(policy)
        self.free_list = [(0, size)]
        self.allocated = {}
        self.freed_names = set()

    def set_policy(self, policy):
        """Accept either first, best, worst or the full policy name."""
        policy = {"first": "first-fit", "best": "best-fit",
                  "worst": "worst-fit"}.get(policy, policy)
        if policy not in POLICIES:
            raise ValueError("unknown policy (use first, best, or worst)")
        with self.lock:
            self.policy = policy
        return policy

    def alloc(self, name, size):
        """Allocate a contiguous range and return its starting address."""
        with self.lock:
            if name in self.allocated:
                raise ValueError("duplicate name")
            if not isinstance(name, str) or not name:
                raise ValueError("name must not be empty")
            if not isinstance(size, int) or size <= 0:
                raise ValueError("size must be a positive integer")

            fitting = [(i, start, end) for i, (start, end) in
                       enumerate(self.free_list) if end - start >= size]
            if not fitting:
                raise MemoryError("out of memory: no contiguous hole fits")

            # Equal-size holes are resolved using the lowest address.
            if self.policy == "first-fit":
                index, start, end = fitting[0]
            elif self.policy == "best-fit":
                index, start, end = min(fitting, key=lambda h: (h[2] - h[1], h[1]))
            else:
                index, start, end = min(fitting, key=lambda h: (-(h[2] - h[1]), h[1]))

            stop = start + size
            self.allocated[name] = (start, stop)
            self.freed_names.discard(name)
            # Remove the hole on an exact fit, or keep the remaining space.
            if stop == end:
                del self.free_list[index]
            else:
                self.free_list[index] = (stop, end)
            assert self.check()
            return start

    def free(self, name):
        """Release a block and coalesce adjacent free ranges."""
        with self.lock:
            if name not in self.allocated:
                if name in self.freed_names:
                    raise ValueError("double free")
                raise ValueError("unknown name")

            released = self.allocated.pop(name)
            self.freed_names.add(name)
            self.free_list.append(released)
            self.free_list.sort()

            merged = []
            for start, end in self.free_list:
                if merged and merged[-1][1] == start:
                    merged[-1] = (merged[-1][0], end)
                else:
                    merged.append((start, end))
            self.free_list = merged
            assert self.check()
            return released

    def compact(self):
        """Pack allocated blocks at the start; return bytes relocated."""
        with self.lock:
            next_address = 0
            moved = 0
            for name, (start, end) in sorted(self.allocated.items(),
                                             key=lambda item: item[1][0]):
                length = end - start
                if start != next_address:
                    moved += length
                    self.allocated[name] = (next_address, next_address + length)
                next_address += length
            self.free_list = [(next_address, self.size)] if next_address < self.size else []
            assert self.check()
            return moved

    def stats(self):
        with self.lock:
            free = sum(end - start for start, end in self.free_list)
            largest = max((end - start for start, end in self.free_list), default=0)
            return {
                "pool": self.size,
                "used": self.size - free,
                "free": free,
                "largest_hole": largest,
                "holes": len(self.free_list),
                "fragmentation": 1 - largest / free if free else 0.0,
            }

    def memory_map(self):
        """Return every free and allocated block, ordered by address."""
        with self.lock:
            blocks = [(start, end, "free", None) for start, end in self.free_list]
            blocks.extend((start, end, "used", name)
                          for name, (start, end) in self.allocated.items())
            return sorted(blocks)

    def check(self):
        """Free and allocated blocks must cover the pool exactly once."""
        with self.lock:
            if self.free_list != sorted(self.free_list):
                return False
            if any(a[1] >= b[0] for a, b in zip(self.free_list, self.free_list[1:])):
                return False
            position = 0
            for start, end, _, _ in self.memory_map():
                if start != position or end <= start:
                    return False
                position = end
            return position == self.size


def ranges(free_list):
    return " ".join(f"[{a},{b})" for a, b in free_list) or "(none)"


def show_stats(allocator):
    s = allocator.stats()
    print(f"pool {s['pool']}   used {s['used']}   free {s['free']}   holes {s['holes']}")
    print(f"largest hole {s['largest_hole']}   fragmentation {s['fragmentation']:.1%}")


def run_command(allocator, line):
    args = line.split("#", 1)[0].split()
    if not args:
        return True
    command, *rest = args
    try:
        if command == "alloc" and len(rest) == 2:
            size = int(rest[1])
            address = allocator.alloc(rest[0], size)
            print(f"{rest[0]}: {size} bytes at [{address},{address + size})")
        elif command == "free" and len(rest) == 1:
            start, end = allocator.free(rest[0])
            print(f"{rest[0]} freed ([{start},{end}))")
        elif command == "policy" and len(rest) == 1:
            print("policy:", allocator.set_policy(rest[0]))
        elif command == "compact" and not rest:
            print(f"Compacted: {allocator.compact()} bytes moved")
        elif command in ("stats", "stat", "memstat") and not rest:
            show_stats(allocator)
        elif command in ("map", "list") and not rest:
            for start, end, state, name in allocator.memory_map():
                label = name if state == "used" else "FREE"
                print(f"[{start},{end}) {end-start} bytes: {label}")
        elif command == "exit" and not rest:
            return False
        else:
            raise ValueError("use alloc NAME SIZE, free NAME, stats, map, "
                             "policy first|best|worst, compact, or exit")
    except (ValueError, MemoryError) as exc:
        print(f"Error: {exc}")
    print("free list:", ranges(allocator.free_list))
    assert allocator.check()
    return True


def run_trace(lines, size, policy):
    allocator = MemoryAllocator(size, policy)
    for line in lines:
        if line.split("#", 1)[0].strip():
            print("\nalloc>", line.strip())
        if not run_command(allocator, line):
            break
    return allocator


def main():
    parser = argparse.ArgumentParser(description="Memory allocation simulator")
    parser.add_argument("--size", type=int, default=1000, help="pool size in bytes")
    parser.add_argument("--policy", choices=POLICIES, default="first-fit")
    parser.add_argument("--trace", type=Path, help="file containing commands")
    parser.add_argument("--compare", action="store_true", help="run the trace with all policies")
    args = parser.parse_args()
    if args.size <= 0:
        parser.error("--size must be positive")
    if args.compare and not args.trace:
        parser.error("--compare requires --trace")
    if args.trace:
        try:
            lines = args.trace.read_text().splitlines()
        except OSError as exc:
            parser.error(str(exc))
        for policy in POLICIES if args.compare else (args.policy,):
            print(f"\n--- {policy} ---")
            allocator = run_trace(lines, args.size, policy)
            print("\nFinal statistics:")
            show_stats(allocator)
    else:
        allocator = MemoryAllocator(args.size, args.policy)
        print(f"pool {args.size} bytes | policy {args.policy}")
        print("Commands: alloc NAME SIZE, free NAME, stats, map, policy, compact, exit")
        try:
            while run_command(allocator, input("alloc> ")):
                pass
        except (EOFError, KeyboardInterrupt):
            print()


if __name__ == "__main__":
    main()

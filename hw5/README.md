# CISC 3320 - Homework 5: Memory Allocator Simulator

Python 3.10 or later; no additional packages required.

## Run

```bash
python3 memory_allocator.py
```

The default pool is 1000 bytes. To choose a different size or initial policy:

```bash
python3 memory_allocator.py --size 2000 --policy best-fit
```

Example commands:

```text
policy first
alloc A 200
alloc B 300
alloc C 150
free B
stats
map
policy worst
exit
```

The policy can be changed at any time without moving existing allocations.
The optional `compact` command moves allocations together and reports bytes moved.

## Lecture trace and tests

```bash
python3 memory_allocator.py --trace workload.txt --compare
python3 -m unittest -v
```

The trace uses the nine operations from Lecture 10, slides 23–24. It uses
the same numeric sizes in bytes as required by the HW5 definition. The
recorded output is in comparison.txt and the results are in Report.txt.

## Design questions

- Representation: a sorted list of free (start, end) ranges and a dictionary
  of allocated names mapped to (start, end). End addresses are exclusive.
- Search: first-fit takes the first fitting hole, best-fit the smallest,
  and worst-fit the largest. Equal-sized holes use the lowest address.
- Coalescing: sort the free list by address, then merge touching ranges.
  A freed block can merge with both its left and right neighbors.
- Edge cases: exact fits remove a hole; zero and negative sizes are rejected.
  Oversized requests and fragmented pools report out of memory. Duplicate
  names, unknown names, and double frees are rejected without changing memory.
- Invariant: ranges never overlap or go out of bounds, the free list has no
  adjacent holes, and used + free always equals the pool size.
- Fragmentation: 1 - (largest free hole / total free memory). If free memory
  is zero, report 0%. Allocation uses the requested size exactly, so no
  internal padding is counted.

The MemoryAllocator class returns values instead of printing; the command
interface handles output separately. Its public operations use a lock.
For PyShell integration, it can be imported and used with alloc, free,
and stats. A full pool raises MemoryError; a caller can report or handle it.
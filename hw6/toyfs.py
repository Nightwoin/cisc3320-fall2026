"""Toy file system based on CISC 3320 Lectures 11 and 12."""
import os
import struct
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

BLOCK_SIZE = 256
NUM_BLOCKS = 256
NUM_INODES = 64
INODE_SIZE = 64
INODE_BITMAP = 1
BLOCK_BITMAP = 2
INODE_TABLE = 3
DATA_START = 19
DIRECT_COUNT = 10
INDIRECT_COUNT = BLOCK_SIZE // 4
MAX_FILE_SIZE = (DIRECT_COUNT + INDIRECT_COUNT) * BLOCK_SIZE
DISK_SIZE = BLOCK_SIZE * NUM_BLOCKS
SUPERBLOCK = struct.Struct("<8s8I")
INODE = struct.Struct("<BI10II")
ENTRY = struct.Struct("<28sI")
POINTERS = struct.Struct("<64I")
MAGIC = b"TOYFS001"
FILE, DIRECTORY = 1, 2
HEADER = (MAGIC, BLOCK_SIZE, NUM_BLOCKS, NUM_INODES, INODE_SIZE,
          INODE_BITMAP, BLOCK_BITMAP, INODE_TABLE, DATA_START)


class FSError(Exception):
    pass


class ToyFS:
    def __init__(self, image_path=None):
        self.lock = threading.RLock()
        self.disk = bytearray(DISK_SIZE)
        self.mkfs()
        if image_path is not None and Path(image_path).exists():
            self.load(image_path)

    # A failed change restores the original disk, including its bitmaps.
    @contextmanager
    def _transaction(self):
        before = self.disk[:]
        try:
            yield
        except Exception:
            self.disk[:] = before
            raise

    def _bit(self, bitmap, index):
        return bool(self.disk[bitmap * BLOCK_SIZE + index // 8] & (1 << (index % 8)))

    def _set_bit(self, bitmap, index, used):
        offset = bitmap * BLOCK_SIZE + index // 8
        mask = 1 << (index % 8)
        if used:
            self.disk[offset] |= mask
        else:
            self.disk[offset] &= ~mask

    def _block(self, number):
        start = number * BLOCK_SIZE
        return self.disk[start:start + BLOCK_SIZE]

    def _write_block(self, number, data):
        start = number * BLOCK_SIZE
        self.disk[start:start + BLOCK_SIZE] = data.ljust(BLOCK_SIZE, b"\0")

    def _alloc_inode(self):
        for number in range(NUM_INODES):
            if not self._bit(INODE_BITMAP, number):
                self._set_bit(INODE_BITMAP, number, True)
                return number
        raise FSError("no free inodes")

    def _alloc_block(self):
        for number in range(DATA_START, NUM_BLOCKS):
            if not self._bit(BLOCK_BITMAP, number):
                self._set_bit(BLOCK_BITMAP, number, True)
                self._write_block(number, b"")
                return number
        raise FSError("disk full")

    def _free_inode(self, number):
        self._set_bit(INODE_BITMAP, number, False)
        self._put_inode(number, 0, 0, [], 0)

    def _free_block(self, number):
        self._set_bit(BLOCK_BITMAP, number, False)

    def _inode(self, number):
        offset = INODE_TABLE * BLOCK_SIZE + number * INODE_SIZE
        kind, size, *pointers = INODE.unpack_from(self.disk, offset)
        return kind, size, pointers[:DIRECT_COUNT], pointers[-1]

    def _put_inode(self, number, kind, size, direct, indirect=0):
        offset = INODE_TABLE * BLOCK_SIZE + number * INODE_SIZE
        direct = list(direct) + [0] * (DIRECT_COUNT - len(direct))
        packed = INODE.pack(kind, size, *direct, indirect)
        self.disk[offset:offset + INODE_SIZE] = packed.ljust(INODE_SIZE, b"\0")

    def _blocks(self, inode):
        _, _, direct, indirect = inode
        blocks = [block for block in direct if block]
        if indirect:
            blocks.extend(block for block in POINTERS.unpack(self._block(indirect)) if block)
        return blocks

    def _release_blocks(self, inode):
        for block in self._blocks(inode):
            self._free_block(block)
        if inode[3]:
            self._free_block(inode[3])

    def mkfs(self):
        with self.lock:
            self.disk[:] = bytes(DISK_SIZE)
            SUPERBLOCK.pack_into(self.disk, 0, *HEADER)
            for block in range(DATA_START):
                self._set_bit(BLOCK_BITMAP, block, True)
            root = self._alloc_inode()
            self._put_inode(root, DIRECTORY, 0, [self._alloc_block()])

    def _parts(self, path):
        if not isinstance(path, str) or not path.startswith("/"):
            raise FSError("absolute path required")
        parts = [part for part in path.split("/") if part]
        for name in parts:
            if name in (".", "..") or "\0" in name:
                raise FSError("invalid name")
            if len(name.encode("utf-8")) > 28:
                raise FSError("name too long")
        return parts

    def _entries(self, number):
        inode = self._inode(number)
        if inode[0] != DIRECTORY:
            raise FSError("not a directory")
        for block in self._blocks(inode):
            for slot in range(BLOCK_SIZE // ENTRY.size):
                offset = block * BLOCK_SIZE + slot * ENTRY.size
                raw, child = ENTRY.unpack_from(self.disk, offset)
                yield raw.rstrip(b"\0").decode("utf-8"), child, offset

    def _find(self, parent, name):
        for entry_name, child, offset in self._entries(parent):
            if entry_name == name:
                return child, offset
        return None

    def _resolve(self, parts):
        number = 0
        for part in parts:
            found = self._find(number, part)
            if found is None:
                raise FSError("not found")
            number = found[0]
        return number

    def _parent(self, path):
        parts = self._parts(path)
        if not parts:
            raise FSError("cannot modify root")
        parent = self._resolve(parts[:-1])
        if self._inode(parent)[0] != DIRECTORY:
            raise FSError("not a directory")
        return parent, parts[-1]

    def _add_entry(self, parent, name, number):
        for entry_name, _, offset in self._entries(parent):
            if not entry_name:
                ENTRY.pack_into(self.disk, offset, name.encode("utf-8"), number)
                return
        kind, size, direct, indirect = self._inode(parent)
        blocks = [block for block in direct if block]
        if len(blocks) == DIRECT_COUNT:
            raise FSError("directory full")
        block = self._alloc_block()
        blocks.append(block)
        self._put_inode(parent, kind, size, blocks, indirect)
        ENTRY.pack_into(self.disk, block * BLOCK_SIZE, name.encode("utf-8"), number)

    def mkdir(self, path):
        with self.lock, self._transaction():
            parent, name = self._parent(path)
            if self._find(parent, name):
                raise FSError("exists")
            number = self._alloc_inode()
            self._put_inode(number, DIRECTORY, 0, [self._alloc_block()])
            self._add_entry(parent, name, number)

    def write(self, path, data):
        with self.lock, self._transaction():
            if not isinstance(data, (bytes, bytearray)):
                raise FSError("write expects bytes")
            if len(data) > MAX_FILE_SIZE:
                raise FSError("file too large")
            parent, name = self._parent(path)
            found = self._find(parent, name)
            if found is None:
                number = self._alloc_inode()
            else:
                number = found[0]
                old = self._inode(number)
                if old[0] != FILE:
                    raise FSError("is a directory")
                self._release_blocks(old)

            blocks = []
            for start in range(0, len(data), BLOCK_SIZE):
                block = self._alloc_block()
                self._write_block(block, data[start:start + BLOCK_SIZE])
                blocks.append(block)
            indirect = 0
            if len(blocks) > DIRECT_COUNT:
                indirect = self._alloc_block()
                extra = blocks[DIRECT_COUNT:]
                self._write_block(indirect, POINTERS.pack(*extra, *([0] * (INDIRECT_COUNT - len(extra)))))
            self._put_inode(number, FILE, len(data), blocks[:DIRECT_COUNT], indirect)
            if found is None:
                self._add_entry(parent, name, number)

    def read(self, path):
        with self.lock:
            inode = self._inode(self._resolve(self._parts(path)))
            if inode[0] != FILE:
                raise FSError("is a directory")
            return bytes(b"".join(self._block(block) for block in self._blocks(inode))[:inode[1]])

    def rm(self, path):
        with self.lock, self._transaction():
            parent, name = self._parent(path)
            found = self._find(parent, name)
            if found is None:
                raise FSError("not found")
            number, offset = found
            inode = self._inode(number)
            if inode[0] == DIRECTORY and any(name for name, _, _ in self._entries(number)):
                raise FSError("directory not empty")
            self._release_blocks(inode)
            self._free_inode(number)
            self.disk[offset:offset + ENTRY.size] = bytes(ENTRY.size)

    def ls(self, path="/"):
        with self.lock:
            number = self._resolve(self._parts(path))
            entries = []
            for name, child, _ in self._entries(number):
                if name:
                    kind, size, _, _ = self._inode(child)
                    entries.append((name + ("/" if kind == DIRECTORY else ""), size))
            return entries

    def stat(self, path):
        with self.lock:
            number = self._resolve(self._parts(path))
            inode = self._inode(number)
            blocks = self._blocks(inode)
            return {"inode": number, "type": "file" if inode[0] == FILE else "directory",
                    "size": inode[1], "blocks": blocks, "indirect": inode[3],
                    "total_blocks": len(blocks) + bool(inode[3])}

    def fsstat(self):
        with self.lock:
            kinds = [self._inode(i)[0] for i in range(NUM_INODES) if self._bit(INODE_BITMAP, i)]
            used = sum(self._bit(BLOCK_BITMAP, b) for b in range(DATA_START, NUM_BLOCKS))
            return {"inodes_used": len(kinds), "inodes_free": NUM_INODES - len(kinds),
                    "data_blocks_used": used, "data_blocks_free": NUM_BLOCKS - DATA_START - used,
                    "files": kinds.count(FILE), "dirs": kinds.count(DIRECTORY)}

    def check(self):
        """Check that all used blocks and inodes are reachable, with no duplicates."""
        with self.lock:
            if len(self.disk) != DISK_SIZE or SUPERBLOCK.unpack_from(self.disk) != HEADER:
                raise FSError("invalid disk image")
            used_inodes = {i for i in range(NUM_INODES) if self._bit(INODE_BITMAP, i)}
            used_blocks = {b for b in range(NUM_BLOCKS) if self._bit(BLOCK_BITMAP, b)}
            reached = set(range(DATA_START))
            visited = set()

            def visit(number):
                if number not in used_inodes or number in visited:
                    raise FSError("invalid inode reference")
                visited.add(number)
                kind, size, direct, indirect = inode = self._inode(number)
                if kind not in (FILE, DIRECTORY):
                    raise FSError("invalid inode type")
                if indirect and not DATA_START <= indirect < NUM_BLOCKS:
                    raise FSError("invalid indirect block")
                blocks = self._blocks(inode)
                expected = (size + BLOCK_SIZE - 1) // BLOCK_SIZE
                if kind == FILE and (size > MAX_FILE_SIZE or len(blocks) != expected
                                     or bool(indirect) != (expected > DIRECT_COUNT)):
                    raise FSError("invalid file size or pointers")
                if kind == DIRECTORY and (not blocks or indirect or size != 0):
                    raise FSError("invalid directory")
                for block in blocks + ([indirect] if indirect else []):
                    if not DATA_START <= block < NUM_BLOCKS or block in reached:
                        raise FSError("invalid or duplicate block")
                    reached.add(block)
                if kind == DIRECTORY:
                    names = set()
                    for name, child, _ in self._entries(number):
                        if name:
                            if name in names or "/" in name or name in (".", ".."):
                                raise FSError("invalid directory entry")
                            names.add(name)
                            visit(child)

            if 0 not in used_inodes or self._inode(0)[0] != DIRECTORY:
                raise FSError("missing root")
            try:
                visit(0)
            except (ValueError, struct.error, RecursionError) as exc:
                raise FSError("corrupt directory or inode") from exc
            if visited != used_inodes or reached != used_blocks:
                raise FSError("bitmap mismatch")
            return True

    def save(self, image_path):
        with self.lock:
            path = Path(image_path)
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                    temp_path = temp.name
                    temp.write(self.disk)
                    temp.flush()
                    os.fsync(temp.fileno())
                os.replace(temp_path, path)
                temp_path = None
            except OSError as exc:
                raise FSError(f"save failed: {exc}") from exc
            finally:
                if temp_path:
                    os.unlink(temp_path)

    def load(self, image_path):
        with self.lock, self._transaction():
            try:
                data = Path(image_path).read_bytes()
            except OSError as exc:
                raise FSError(f"load failed: {exc}") from exc
            if len(data) != DISK_SIZE:
                raise FSError("invalid disk image size")
            self.disk[:] = data
            self.check()
